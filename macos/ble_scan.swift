// Read-only 20-second BLE advertisement scan. No pairing or GATT connection.
import CoreBluetooth
import Foundation

final class Scanner: NSObject, CBCentralManagerDelegate {
    private var manager: CBCentralManager!
    private var matches = Set<UUID>()
    private var started = false

    override init() {
        super.init()
        manager = CBCentralManager(delegate: self, queue: .main)
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        guard central.state == .poweredOn else {
            if central.state == .unauthorized || central.state == .unsupported || central.state == .poweredOff {
                print("BLE unavailable: \(central.state.rawValue)")
                CFRunLoopStop(CFRunLoopGetMain())
            }
            return
        }
        guard !started else { return }
        started = true
        print("Scanning BLE advertisements for 20 seconds…")
        fflush(stdout)
        manager.scanForPeripherals(withServices: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) {
            self.manager.stopScan()
            print("Station Max BLE candidates: \(self.matches.count)")
            print("BLE advertising alone does not identify SKU, revision or firmware.")
            CFRunLoopStop(CFRunLoopGetMain())
        }
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        guard let data = advertisementData[CBAdvertisementDataManufacturerDataKey] as? Data,
              data.count >= 3,
              UInt16(data[0]) | (UInt16(data[1]) << 8) == 2309,
              data[2] == 2 else { return }
        matches.insert(peripheral.identifier)
    }
}

let scanner = Scanner()
RunLoop.main.run(until: Date().addingTimeInterval(30))
_ = scanner
