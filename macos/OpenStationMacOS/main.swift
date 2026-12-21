import Foundation
import IOKit
import SwiftUI
import UniformTypeIdentifiers

private let amlogicVendorID: UInt16 = 0x1B8E
private let worldCupProductID: UInt16 = 0xC003

struct USBIdentity: Equatable {
    let vendorID: UInt16
    let productID: UInt16

    var isWorldCup: Bool {
        vendorID == amlogicVendorID && productID == worldCupProductID
    }
}

enum USBDiscoveryError: LocalizedError {
    case registryAccess(kern_return_t)

    var errorDescription: String? {
        switch self {
        case .registryAccess(let code):
            return "Не удалось прочитать реестр USB (код IOKit: \(code))."
        }
    }
}

enum USBDiscovery {
    /// Only enumerates IORegistry services. It never opens a USB interface or sends a transfer.
    static func scan() throws -> [USBIdentity] {
        var iterator: io_iterator_t = 0
        let result = IOServiceGetMatchingServices(
            kIOMainPortDefault,
            IOServiceMatching("IOUSBHostDevice"),
            &iterator
        )
        guard result == KERN_SUCCESS else { throw USBDiscoveryError.registryAccess(result) }
        defer { IOObjectRelease(iterator) }

        var identities: [USBIdentity] = []
        while case let service = IOIteratorNext(iterator), service != 0 {
            defer { IOObjectRelease(service) }
            guard
                let vendor = numberProperty("idVendor", of: service),
                let product = numberProperty("idProduct", of: service),
                (0...Int(UInt16.max)).contains(vendor),
                (0...Int(UInt16.max)).contains(product)
            else { continue }
            identities.append(USBIdentity(vendorID: UInt16(vendor), productID: UInt16(product)))
        }
        return identities
    }

    private static func numberProperty(_ name: String, of service: io_service_t) -> Int? {
        guard let unmanaged = IORegistryEntryCreateCFProperty(service, name as CFString, kCFAllocatorDefault, 0) else {
            return nil
        }
        return (unmanaged.takeRetainedValue() as? NSNumber)?.intValue
    }
}

enum ReadOnlyEngine {
    static func run(_ arguments: [String]) -> [String: Any] {
        guard let script = Bundle.main.resourceURL?.appendingPathComponent("engine/bridge.py"),
              FileManager.default.fileExists(atPath: script.path) else {
            return ["message": "Python-движок не включён в эту сборку."]
        }
        let python = URL(fileURLWithPath: "/usr/bin/python3")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            return ["message": "Python 3 не найден. Установите Xcode Command Line Tools для этой сборки разработки."]
        }
        let process = Process()
        process.executableURL = python
        process.arguments = ["-I", script.path] + arguments
        let stdout = Pipe()
        let stderr = Pipe()
        process.standardOutput = stdout
        process.standardError = stderr
        do {
            try process.run()
            let data = stdout.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            guard
                let result = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            else { return ["message": "Python-движок вернул некорректный ответ."] }
            return result
        } catch {
            return ["message": "Не удалось запустить Python-движок: \(error.localizedDescription)"]
        }
    }
}

@MainActor
final class DiscoveryModel: ObservableObject {
    @Published private(set) var deviceCount = 0
    @Published private(set) var lastError: String?
    @Published private(set) var lastScan: Date?
    @Published private(set) var logLines: [String] = []
    @Published private(set) var romStatus = "ROM ещё не проверен"
    @Published private(set) var inspectingROM = false
    @Published private(set) var identityStatus = "Identity ещё не прочитан"
    @Published private(set) var probingIdentity = false

    private var previousCount: Int?
    private let logURL: URL = {
        let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return root.appendingPathComponent("OpenStationMacOS", isDirectory: true)
            .appendingPathComponent("discovery.log")
    }()

    func scan() {
        do {
            let devices = try USBDiscovery.scan()
            let count = devices.filter(\.isWorldCup).count
            deviceCount = count
            lastError = nil
            lastScan = Date()
            if previousCount != count {
                appendLog(count == 0 ? "Amlogic WorldCup не обнаружен" : "Amlogic WorldCup обнаружен: \(count) устройство(а)")
                identityStatus = "Identity ещё не прочитан"
            }
            previousCount = count
        } catch {
            deviceCount = 0
            lastError = error.localizedDescription
            lastScan = Date()
            appendLog("Ошибка обнаружения: \(error.localizedDescription)")
        }
    }

    func inspectROM(_ folder: URL) {
        guard !inspectingROM else { return }
        inspectingROM = true
        romStatus = "Проверка ROM: размеры и SHA-256…"
        appendLog("Начата локальная проверка ROM")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let access = folder.startAccessingSecurityScopedResource()
            defer { if access { folder.stopAccessingSecurityScopedResource() } }
            let result = ReadOnlyEngine.run(["inspect-rom", "--rom-dir", folder.path])
            let message = result["message"] as? String ?? "Нет ответа Python-движка"
            Task { @MainActor [weak self] in
                self?.romStatus = message
                self?.inspectingROM = false
                self?.appendLog("Проверка ROM завершена: \(message)")
            }
        }
    }

    func probeIdentity() {
        guard deviceCount == 1, !probingIdentity else { return }
        probingIdentity = true
        identityStatus = "Чтение Identity…"
        appendLog("Начат явный запрос Identity (USB IN)")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = ReadOnlyEngine.run(["probe-usb"])
            var message = result["message"] as? String ?? "Нет ответа Python-движка"
            if let identity = result["identity"] as? [String: Any] {
                let mode = identity["mode"] as? String ?? "unknown"
                if identity["password_blocked"] as? Bool == true {
                    message = "BootROM: пароль требуется, Password OK=0. USB-прошивка заблокирована."
                } else {
                    message = "Режим: \(mode). Модель и совместимость не подтверждены."
                }
            }
            Task { @MainActor [weak self] in
                self?.identityStatus = message
                self?.probingIdentity = false
                self?.appendLog("Identity: \(message)")
            }
        }
    }

    private func appendLog(_ message: String) {
        let line = "\(Date().formatted(date: .numeric, time: .standard))  \(message)"
        logLines.append(line)
        if logLines.count > 200 { logLines.removeFirst(logLines.count - 200) }
        do {
            try FileManager.default.createDirectory(at: logURL.deletingLastPathComponent(), withIntermediateDirectories: true)
            let data = Data((line + "\n").utf8)
            if FileManager.default.fileExists(atPath: logURL.path) {
                let handle = try FileHandle(forWritingTo: logURL)
                defer { try? handle.close() }
                try handle.seekToEnd()
                try handle.write(contentsOf: data)
            } else {
                try data.write(to: logURL, options: .atomic)
            }
        } catch {
            // In-memory log remains available if the local file cannot be written.
        }
    }
}

struct ContentView: View {
    @StateObject private var model = DiscoveryModel()
    @State private var scanTimer: Timer?
    @State private var showingROMPicker = false

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                Text("OpenStation для macOS").font(.title2.bold())
                Spacer()
                Button("Проверить USB") { model.scan() }
            }

            GroupBox("Обнаружение") {
                VStack(alignment: .leading, spacing: 10) {
                    Label(
                        model.deviceCount > 0 ? "Обнаружено устройств Amlogic WorldCup: \(model.deviceCount)" : "Amlogic WorldCup не обнаружен",
                        systemImage: model.deviceCount > 0 ? "cable.connector" : "questionmark.circle"
                    )
                    Text("USB ID 1B8E:C003 не подтверждает модель станции или совместимость прошивки.")
                        .foregroundStyle(.secondary)
                    HStack {
                        Button("Прочитать Identity") { model.probeIdentity() }
                            .disabled(model.deviceCount != 1 || model.probingIdentity)
                        if model.probingIdentity { ProgressView() }
                    }
                    Text(model.identityStatus)
                    Text("Запрос выполняется только по нажатию; без изменения конфигурации USB.")
                        .font(.caption).foregroundStyle(.secondary)
                    if let error = model.lastError { Text(error).foregroundStyle(.red) }
                    if let date = model.lastScan {
                        Text("Последняя проверка: \(date.formatted(date: .numeric, time: .standard))")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 4)
            }

            GroupBox("Совместимость") {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Модель: не определена")
                    Text("Аппаратная ревизия: не определена")
                    Text("Версия прошивки: не определена")
                    Text("Операции записи недоступны")
                        .fontWeight(.semibold)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 4)
            }

            GroupBox("ROM") {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Button("Выбрать папку ROM…") { showingROMPicker = true }
                            .disabled(model.inspectingROM)
                        if model.inspectingROM { ProgressView() }
                    }
                    Text(model.romStatus)
                    Text("Проверка файлов не подтверждает совместимость с подключённой станцией.")
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 4)
            }

            Text("Журнал").font(.headline)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    ForEach(Array(model.logLines.enumerated()), id: \.offset) { _, line in
                        Text(line).font(.system(.caption, design: .monospaced))
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
            .frame(minHeight: 100)
            .padding(8)
            .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 8))
        }
        .padding(24)
        .frame(minWidth: 620, minHeight: 550)
        .fileImporter(isPresented: $showingROMPicker, allowedContentTypes: [.folder]) { result in
            if case .success(let folder) = result { model.inspectROM(folder) }
        }
        .onAppear {
            model.scan()
            scanTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { _ in
                Task { @MainActor in model.scan() }
            }
        }
        .onDisappear {
            scanTimer?.invalidate()
            scanTimer = nil
        }
    }
}

@main
struct OpenStationMacOSApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}
