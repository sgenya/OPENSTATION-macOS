import Foundation

/// Bounded assembly and interpretation of setup responses. This file performs no BLE I/O.
struct BLEWifiListAssembler {
    static let capacity = 65_536
    private(set) var buffer = Data()

    mutating func reset() { buffer.removeAll(keepingCapacity: false) }

    mutating func append(_ chunk: Data) -> Data? {
        guard !chunk.isEmpty else { return nil }
        if !buffer.isEmpty && Self.looksLikeStart(chunk) { reset() }
        if buffer.count + chunk.count > Self.capacity { reset() }
        guard chunk.count <= Self.capacity else { return nil }
        buffer.append(chunk)
        guard buffer.lastNonWhitespace == UInt8(ascii: "]") else { return nil }
        let result = buffer
        reset()
        return result
    }

    private static func looksLikeStart(_ data: Data) -> Bool {
        let bytes = Array(data.prefix(24))
        guard let opening = bytes.firstIndex(of: UInt8(ascii: "[")) else { return false }
        let rest = bytes.dropFirst(opening + 1).drop(while: { $0.isASCIIWhitespace })
        return rest.first == UInt8(ascii: "{")
    }
}

private extension UInt8 {
    var isASCIIWhitespace: Bool { self == 32 || self == 9 || self == 10 || self == 13 }
}

private extension Data {
    var lastNonWhitespace: UInt8? { self.reversed().first(where: { !$0.isASCIIWhitespace }) }
}

enum BLESetupResponse {
    /// An exact SSID match in the station's own scan. nil means absent or invalid data.
    static func network(_ ssid: String, in payload: Data) -> (visible: Bool, secure: Bool?) {
        guard !ssid.isEmpty, payload.count <= BLEWifiListAssembler.capacity,
              let entries = (try? JSONSerialization.jsonObject(with: payload)) as? [[String: Any]] else {
            return (false, nil)
        }
        guard let entry = entries.first(where: { ($0["ssid"] as? String) == ssid }) else {
            return (false, nil)
        }
        return (true, entry["secure"] as? Bool)
    }

    /// Mirrors Android's UNKNOWN+hash decision for a visible secured network.
    static func preferHashPath(visible: Bool, secure: Bool?) -> Bool {
        visible && secure != false
    }

    /// Only a numeric top-level status field is accepted.
    static func statusCode(_ payload: Data) -> Int? {
        guard payload.count <= 4096,
              let object = (try? JSONSerialization.jsonObject(with: payload)) as? [String: Any],
              let value = object["status"] as? NSNumber,
              CFGetTypeID(value) != CFBooleanGetTypeID() else { return nil }
        let code = value.intValue
        return NSNumber(value: code) == value ? code : nil
    }

    static func isError(_ code: Int) -> Bool { (1...7).contains(code) }
    static func isTerminalSuccess(_ code: Int) -> Bool { [101, 102, 108, 109].contains(code) }
}
