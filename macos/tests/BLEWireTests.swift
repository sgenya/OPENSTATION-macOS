import Foundation

@main
struct BLEWireTests {
    static func main() throws {
        let record = try BLEWire.credentials(ssid: "test", password: "pass")
        precondition(record == Data([2, 4, 116, 101, 115, 116, 4, 112, 97, 115, 115, 0]))
        let payload = BLEWire.connectPayload(record: record)
        precondition(String(data: payload, encoding: .utf8) == "{\"plaintext\":\"AgR0ZXN0BHBhc3MA\"}")
        let frames = try BLEWire.frames(payload: payload, attMTU: 23)
        precondition(frames.count == 3)
        precondition(Array(frames[0].prefix(5)) == [1, 0, 0, 0, 32])
        precondition(Data(frames.enumerated().flatMap { index, frame in index == 0 ? Array(frame.dropFirst(5)) : Array(frame) }) == payload)
        do {
            _ = try BLEWire.frames(payload: payload, attMTU: 8)
            fatalError("small MTU accepted")
        } catch BLEWireError.mtuTooSmall {}
        var queue = try BLEFrameQueue(payload: payload, maximumWriteLength: 20)
        let first = try queue.next()
        precondition(first == frames[0])
        do {
            _ = try queue.next()
            fatalError("second frame sent without ACK")
        } catch BLETransferError.invalidState {}
        let second = try queue.acknowledge()
        let third = try queue.acknowledge()
        let done = try queue.acknowledge()
        precondition(second == frames[1])
        precondition(third == frames[2])
        precondition(done == nil)
        precondition(queue.complete)
        print("BLE wire tests passed")
    }
}
