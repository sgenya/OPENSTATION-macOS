import Foundation
import CoreBluetooth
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

final class BLEDiscovery: NSObject, ObservableObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    @Published private(set) var status = "Поиск BLE ещё не запускался"
    @Published private(set) var candidateCount = 0
    @Published private(set) var scanning = false
    @Published private(set) var probing = false
    @Published private(set) var scanSummary = ""
    private var manager: CBCentralManager!
    private var candidates = [UUID: CBPeripheral]()
    private var discoveredBLE = Set<UUID>()
    private var manufacturerBLE = Set<UUID>()
    private var stationCompanyBLE = Set<UUID>()
    private var target: CBPeripheral?
    private var scanGeneration = 0
    private var probeGeneration = 0
    private var requestedSSID = ""
    private var identitySummary = "deviceId не прочитан"
    private var wifiList: CBCharacteristic?
    private var wifiListAssembler = BLEWifiListAssembler()
    private let configurationService = CBUUID(string: "664578b6-c390-42d8-956e-c1ae8b646436")
    private let connectCharacteristic = CBUUID(string: "f25d4a0d-6266-4254-943e-3e20606f2fa6")
    private let statusCharacteristic = CBUUID(string: "9879f69f-510f-4a0c-b500-79de90342997")
    private let deviceIDCharacteristic = CBUUID(string: "4276d829-46ce-4ce9-9f30-30dbb9a43724")
    private let wifiListCharacteristic = CBUUID(string: "e985aa00-e701-4d5d-96b9-f38ae3d7ee16")

    override init() {
        super.init()
        manager = CBCentralManager(delegate: self, queue: DispatchQueue.main)
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        if central.state != .poweredOn {
            stop()
            if probing { finishProbe("Bluetooth стал недоступен во время чтения") }
            status = "Bluetooth недоступен: \(central.state.rawValue)"
        } else if !scanning {
            status = "Bluetooth готов к поиску"
        }
    }

    func start() {
        guard !probing else { return }
        guard manager.state == .poweredOn else {
            status = "Включите Bluetooth и разрешите приложению доступ к нему"
            return
        }
        stop()
        candidates.removeAll()
        discoveredBLE.removeAll()
        manufacturerBLE.removeAll()
        stationCompanyBLE.removeAll()
        candidateCount = 0
        scanSummary = ""
        scanning = true
        status = "Пассивный поиск кандидатов Station Max (20 с)…"
        scanGeneration += 1
        let generation = scanGeneration
        manager.scanForPeripherals(withServices: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) { [weak self] in
            guard let self, self.scanGeneration == generation else { return }
            self.stop()
            self.scanSummary = "BLE-устройств: \(self.discoveredBLE.count), с данными производителя: \(self.manufacturerBLE.count), с кодом Яндекса: \(self.stationCompanyBLE.count)."
            self.status = self.candidateCount == 0
                ? "Кандидаты Station Max по BLE не обнаружены"
                : "Кандидатов Station Max по BLE: \(self.candidateCount). Модель и совместимость не подтверждены."
        }
    }

    func stop() {
        if scanning { manager.stopScan() }
        scanning = false
        scanGeneration += 1
    }

    func probeService(targetSSID: String) {
        guard !scanning, !probing, candidates.count == 1,
              let peripheral = candidates.values.first else { return }
        probing = true
        requestedSSID = targetSSID.trimmingCharacters(in: .whitespacesAndNewlines)
        identitySummary = "deviceId не прочитан"
        wifiList = nil
        wifiListAssembler.reset()
        target = peripheral
        peripheral.delegate = self
        probeGeneration += 1
        let generation = probeGeneration
        status = "Подключение для чтения BLE-сервиса…"
        manager.connect(peripheral)
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) { [weak self] in
            guard let self, self.probing, self.probeGeneration == generation else { return }
            self.finishProbe("Чтение BLE-сервиса превысило 20 с; \(self.identitySummary)")
        }
    }

    private func finishProbe(_ message: String) {
        status = message
        probing = false
        probeGeneration += 1
        if let target {
            manager.cancelPeripheralConnection(target)
        }
        target = nil
        wifiList = nil
        wifiListAssembler.reset()
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        guard probing, peripheral == target else { return }
        status = "Чтение списка BLE-сервисов…"
        peripheral.discoverServices([configurationService])
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        guard probing, peripheral == target else { return }
        finishProbe("Не удалось подключиться для чтения BLE-сервиса")
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        guard probing, peripheral == target else { return }
        finishProbe("BLE-соединение завершилось до чтения сервиса")
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard probing, peripheral == target else { return }
        guard error == nil, let service = peripheral.services?.first(where: { $0.uuid == configurationService }) else {
            finishProbe("Сервис настройки Station Max не обнаружен")
            return
        }
        peripheral.discoverCharacteristics([connectCharacteristic, statusCharacteristic, deviceIDCharacteristic, wifiListCharacteristic], for: service)
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        guard probing, peripheral == target else { return }
        guard error == nil, let characteristics = service.characteristics else {
            finishProbe("Не удалось прочитать характеристики BLE-сервиса")
            return
        }
        let uuids = Set(characteristics.map(\.uuid))
        guard uuids.contains(connectCharacteristic), uuids.contains(statusCharacteristic) else {
            finishProbe("BLE-сервис неполный; совместимость не подтверждена")
            return
        }
        wifiList = characteristics.first(where: { $0.uuid == wifiListCharacteristic && $0.properties.contains(.read) })
        if let identity = characteristics.first(where: { $0.uuid == deviceIDCharacteristic && $0.properties.contains(.read) }) {
            status = "BLE-сервис найден; читаю deviceId без записи…"
            peripheral.readValue(for: identity)
        } else {
            identitySummary = "deviceId недоступен для чтения"
            readWifiList(peripheral)
        }
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard probing, peripheral == target else { return }
        if characteristic.uuid == deviceIDCharacteristic {
            if error == nil, let value = characteristic.value, !value.isEmpty {
                identitySummary = "deviceId получен (\(value.count) байт; значение скрыто)"
            } else {
                identitySummary = "deviceId прочитать не удалось"
            }
            readWifiList(peripheral)
        } else if characteristic.uuid == wifiListCharacteristic {
            guard error == nil, let value = characteristic.value, !value.isEmpty else {
                finishProbe("\(identitySummary); wifiList прочитать не удалось. Совместимость не подтверждена")
                return
            }
            if let assembled = wifiListAssembler.append(value) {
                guard (try? JSONSerialization.jsonObject(with: assembled)) is [[String: Any]] else {
                    finishProbe("\(identitySummary); wifiList имеет неизвестный формат. Совместимость не подтверждена")
                    return
                }
                let network = BLESetupResponse.network(requestedSSID, in: assembled)
                let networkSummary = requestedSSID.isEmpty ? "wifiList получен (имена скрыты)"
                    : (network.visible ? "указанная сеть видна станции" : "указанная сеть не найдена в wifiList")
                finishProbe("\(identitySummary); \(networkSummary). Совместимость не подтверждена")
            } else if wifiListAssembler.buffer.count >= BLEWifiListAssembler.capacity {
                finishProbe("\(identitySummary); wifiList превышает предел чтения")
            } else {
                let generation = probeGeneration
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { [weak self, weak peripheral] in
                    guard let self, let peripheral, self.probing, self.probeGeneration == generation,
                          let wifiList = self.wifiList else { return }
                    peripheral.readValue(for: wifiList)
                }
            }
        }
    }

    private func readWifiList(_ peripheral: CBPeripheral) {
        guard let wifiList else {
            finishProbe("\(identitySummary); wifiList недоступен для чтения. Совместимость не подтверждена")
            return
        }
        status = "\(identitySummary); читаю wifiList без передачи настроек…"
        peripheral.readValue(for: wifiList)
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        discoveredBLE.insert(peripheral.identifier)
        guard let data = advertisementData[CBAdvertisementDataManufacturerDataKey] as? Data,
              data.count >= 2 else { return }
        manufacturerBLE.insert(peripheral.identifier)
        guard UInt16(data[0]) | (UInt16(data[1]) << 8) == 2309 else { return }
        stationCompanyBLE.insert(peripheral.identifier)
        guard data.count >= 3,
              data[2] == 2 else { return }
        candidates[peripheral.identifier] = peripheral
        candidateCount = candidates.count
        status = "Кандидатов Station Max по BLE: \(candidateCount). Поиск продолжается…"
    }
}

enum ReadOnlyEngine {
    static func run(_ arguments: [String]) -> [String: Any] {
        guard let engine = Bundle.main.resourceURL?.appendingPathComponent("Engine/OpenStationEngine"),
              FileManager.default.isExecutableFile(atPath: engine.path) else {
            return ["message": "Автономный диагностический движок не включён в эту сборку."]
        }
        let process = Process()
        process.executableURL = engine
        process.arguments = arguments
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
    @Published private(set) var otaStatus = "OTA 5000000921 ещё не проверен"
    @Published private(set) var inspectingOTA = false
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

    func inspectOTA(_ file: URL) {
        guard !inspectingOTA else { return }
        inspectingOTA = true
        otaStatus = "Проверка OTA: размер и SHA-256…"
        appendLog("Начата локальная проверка OTA")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let access = file.startAccessingSecurityScopedResource()
            defer { if access { file.stopAccessingSecurityScopedResource() } }
            let result = ReadOnlyEngine.run(["inspect-ota", "--file", file.path])
            let message = result["message"] as? String ?? "Нет ответа Python-движка"
            Task { @MainActor [weak self] in
                self?.otaStatus = message
                self?.inspectingOTA = false
                self?.appendLog("Проверка OTA завершена: \(message)")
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
    @StateObject private var ble = BLEDiscovery()
    @State private var probeSSID = ""
    @State private var scanTimer: Timer?
    @State private var showingROMPicker = false
    @State private var showingOTAPicker = false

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

            GroupBox("Bluetooth") {
                VStack(alignment: .leading, spacing: 8) {
                    Button("Найти станцию по BLE") { ble.start() }
                        .disabled(ble.scanning || ble.probing)
                    TextField("Имя сети для проверки видимости (необязательно)", text: $probeSSID)
                        .textFieldStyle(.roundedBorder)
                    Button("Прочитать BLE-сервис") { ble.probeService(targetSSID: probeSSID) }
                        .disabled(ble.scanning || ble.probing || ble.candidateCount != 1)
                    Text(ble.status)
                    if !ble.scanSummary.isEmpty { Text(ble.scanSummary).font(.caption).foregroundStyle(.secondary) }
                    Text("Только поиск, чтение deviceId и wifiList; без передачи настроек. Имена найденных сетей не показываются.")
                        .font(.caption).foregroundStyle(.secondary)
                    Text("Передача Wi-Fi станет доступна после проверки устройства и отдельного подтверждения.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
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

            GroupBox("Сервисный OTA 5000000921") {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Button("Выбрать OTA-архив…") { showingOTAPicker = true }
                            .disabled(model.inspectingOTA)
                        if model.inspectingOTA { ProgressView() }
                    }
                    Text(model.otaStatus)
                    Text("Проверяется только локальный файл; на колонку он не отправляется.")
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
        .frame(minWidth: 620, minHeight: 650)
        .fileImporter(isPresented: $showingROMPicker, allowedContentTypes: [.folder]) { result in
            if case .success(let folder) = result { model.inspectROM(folder) }
        }
        .fileImporter(isPresented: $showingOTAPicker, allowedContentTypes: [UTType(filenameExtension: "zip") ?? .data]) { result in
            if case .success(let file) = result { model.inspectOTA(file) }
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
            ble.stop()
        }
    }
}

@main
struct OpenStationMacOSApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}
