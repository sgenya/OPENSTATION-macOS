import CoreBluetooth
import Foundation

enum BLETransferError: Error {
    case notConnected
    case characteristicNotWritable
    case invalidState
    case writeRejected
    case writeTimedOut
    case cancelled
}

/// One ATT write-with-response at a time. No payload bytes are logged.
struct BLEFrameQueue {
    private var frames: [Data]
    private var index = 0
    private var waitingForAck = false

    init(payload: Data, maximumWriteLength: Int) throws {
        // CoreBluetooth reports application bytes; BLEWire expects ATT MTU.
        frames = try BLEWire.frames(payload: payload, attMTU: maximumWriteLength + 3)
    }

    var complete: Bool { frames.isEmpty }

    mutating func next() throws -> Data {
        guard !waitingForAck, index < frames.count else { throw BLETransferError.invalidState }
        waitingForAck = true
        return frames[index]
    }

    mutating func acknowledge() throws -> Data? {
        guard waitingForAck, index < frames.count else { throw BLETransferError.invalidState }
        waitingForAck = false
        index += 1
        if index == frames.count {
            frames.removeAll(keepingCapacity: false)
            index = 0
            return nil
        }
        return try next()
    }

    mutating func discard() {
        frames.removeAll(keepingCapacity: false)
        waitingForAck = false
        index = 0
    }
}

/// Transmits only a prebuilt credential payload. The caller must forward
/// didWriteValueFor from its CBPeripheralDelegate and verify setup status.
final class BLECredentialTransfer {
    private let peripheral: CBPeripheral
    private let characteristic: CBCharacteristic
    private var queue: BLEFrameQueue
    private let completion: (Result<Void, Error>) -> Void
    private var finished = false
    private var started = false
    private var writeGeneration = 0

    init(peripheral: CBPeripheral, characteristic: CBCharacteristic, payload: Data,
         completion: @escaping (Result<Void, Error>) -> Void) throws {
        guard peripheral.state == .connected else { throw BLETransferError.notConnected }
        guard characteristic.properties.contains(.write) else { throw BLETransferError.characteristicNotWritable }
        self.peripheral = peripheral
        self.characteristic = characteristic
        self.queue = try BLEFrameQueue(payload: payload,
                                       maximumWriteLength: peripheral.maximumWriteValueLength(for: .withResponse))
        self.completion = completion
    }

    func start() {
        guard !finished, !started else { return }
        started = true
        do { try send(queue.next()) }
        catch { finish(.failure(error)) }
    }

    func didWriteValue(for written: CBCharacteristic, error: Error?) {
        guard !finished, written.uuid == characteristic.uuid else { return }
        if let error {
            finish(.failure(error))
            return
        }
        do {
            if let frame = try queue.acknowledge() {
                try send(frame)
            } else {
                finish(.success(()))
            }
        } catch { finish(.failure(error)) }
    }

    func cancel() {
        if !finished { finish(.failure(BLETransferError.cancelled)) }
    }

    private func send(_ frame: Data) throws {
        guard frame.count <= peripheral.maximumWriteValueLength(for: .withResponse) else {
            throw BLEWireError.mtuTooSmall
        }
        writeGeneration += 1
        let generation = writeGeneration
        peripheral.writeValue(frame, for: characteristic, type: .withResponse)
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) { [weak self] in
            guard let self, !self.finished, self.writeGeneration == generation else { return }
            self.finish(.failure(BLETransferError.writeTimedOut))
        }
    }

    private func finish(_ result: Result<Void, Error>) {
        guard !finished else { return }
        finished = true
        writeGeneration += 1
        queue.discard()
        completion(result)
    }
}
