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
        var list = BLEWifiListAssembler()
        let wifiJSON = Data("[{\"ssid\":\"mac1\",\"secure\":true},{\"ssid\":\"guest\",\"secure\":false}]".utf8)
        precondition(list.append(wifiJSON.prefix(18)) == nil)
        let assembled = list.append(wifiJSON.dropFirst(18))
        precondition(assembled == wifiJSON && list.buffer.isEmpty)
        let secure = BLESetupResponse.network("mac1", in: assembled!)
        precondition(secure.visible && secure.secure == true)
        precondition(BLESetupResponse.preferHashPath(visible: secure.visible, secure: secure.secure))
        let open = BLESetupResponse.network("guest", in: wifiJSON)
        precondition(open.visible && open.secure == false)
        precondition(!BLESetupResponse.preferHashPath(visible: open.visible, secure: open.secure))
        precondition(!BLESetupResponse.network("mac", in: wifiJSON).visible)
        precondition(list.append(Data("[{\"ssid\":\"stale\"".utf8)) == nil)
        precondition(list.append(wifiJSON) == wifiJSON)
        precondition(BLESetupResponse.statusCode(Data("{\"status\":109}".utf8)) == 109)
        precondition(BLESetupResponse.isTerminalSuccess(109))
        precondition(BLESetupResponse.isError(3))
        precondition(BLESetupResponse.statusCode(Data("{\"status\":true}".utf8)) == nil)
        precondition(BLESetupResponse.statusCode(Data("{\"nested\":{\"status\":109}}".utf8)) == nil)
        print("BLE wire tests passed")
    }
}
