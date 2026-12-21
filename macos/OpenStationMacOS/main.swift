import Foundation
import IOKit
import SwiftUI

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

@MainActor
final class DiscoveryModel: ObservableObject {
    @Published private(set) var deviceCount = 0
    @Published private(set) var lastError: String?
    @Published private(set) var lastScan: Date?
    @Published private(set) var logLines: [String] = []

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
            }
            previousCount = count
        } catch {
            deviceCount = 0
            lastError = error.localizedDescription
            lastScan = Date()
            appendLog("Ошибка обнаружения: \(error.localizedDescription)")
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
        .frame(minWidth: 620, minHeight: 470)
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
