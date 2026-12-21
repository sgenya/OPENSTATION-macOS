import Foundation

enum BLEWireError: Error {
    case invalidWiFiType
    case missingSSID
    case fieldTooLong
    case payloadTooLarge
    case mtuTooSmall
}

/// Pure wire encoding matching the Station Max setup protocol; no Bluetooth I/O.
enum BLEWire {
    static func credentials(ssid: String, password: String, token: String = "", unknownNetwork: Bool = false) throws -> Data {
        var record = Data([unknownNetwork ? 3 : 2])
        if unknownNetwork {
            let hash = ssid.utf16.reduce(Int32(0)) { ($0 &* 31) &+ Int32($1) } % 32767
            record.append(UInt8(truncatingIfNeeded: hash))
            record.append(UInt8(truncatingIfNeeded: hash >> 8))
        } else {
            guard !ssid.isEmpty else { throw BLEWireError.missingSSID }
            try appendSized(ssid, to: &record)
        }
        try appendSized(password, to: &record)
        try appendSized(token, to: &record)
        return record
    }

    static func connectPayload(record: Data) -> Data {
        Data("{\"plaintext\":\"\(record.base64EncodedString())\"}".utf8)
    }

    static func frames(payload: Data, attMTU: Int) throws -> [Data] {
        let frameMTU = attMTU - 3
        guard frameMTU >= 6 else { throw BLEWireError.mtuTooSmall }
        guard payload.count <= 1_048_576 else { throw BLEWireError.payloadTooLarge }
        let firstCount = min(payload.count, frameMTU - 5)
        let total = UInt32(payload.count)
        var first = Data([
            1,
            UInt8(truncatingIfNeeded: total >> 24),
            UInt8(truncatingIfNeeded: total >> 16),
            UInt8(truncatingIfNeeded: total >> 8),
            UInt8(truncatingIfNeeded: total),
        ])
        first.append(payload.prefix(firstCount))
        var result = [first]
        var offset = firstCount
        let laterCapacity = min(frameMTU - 5, 2048)
        while offset < payload.count {
            let count = min(laterCapacity, payload.count - offset)
            result.append(Data(payload[offset ..< offset + count]))
            offset += count
        }
        return result
    }

    private static func appendSized(_ string: String, to record: inout Data) throws {
        let bytes = Data(string.utf8)
        guard bytes.count <= 255 else { throw BLEWireError.fieldTooLong }
        record.append(UInt8(bytes.count))
        record.append(bytes)
    }
}
