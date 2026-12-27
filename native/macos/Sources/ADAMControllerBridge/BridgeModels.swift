import Foundation

public let nativeBridgeFormat = "adamaudio-controller/native-bridge"
public let nativeBridgeProtocol = 1
public let nativeBridgeMaximumFrame = 64 * 1024

public enum JSONValue: Codable, Equatable, Sendable {
    case string(String)
    case number(Double)
    case bool(Bool)

    public init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let value = try? container.decode(Bool.self) {
            self = .bool(value)
        } else if let value = try? container.decode(Double.self) {
            self = .number(value)
        } else if let value = try? container.decode(String.self) {
            self = .string(value)
        } else {
            throw DecodingError.typeMismatch(
                JSONValue.self,
                .init(codingPath: decoder.codingPath, debugDescription: "Unsupported JSON value")
            )
        }
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .number(let value): try container.encode(value)
        case .bool(let value): try container.encode(value)
        }
    }
}

public struct BridgeRequest: Encodable, Equatable, Sendable {
    public let protocolVersion: Int
    public let id: String
    public let method: String
    public let expectedRevision: Int?
    public let params: [String: JSONValue]?

    enum CodingKeys: String, CodingKey {
        case protocolVersion = "protocol"
        case id, method
        case expectedRevision = "expected_revision"
        case params
    }

    public init(
        id: String,
        method: String,
        expectedRevision: Int? = nil,
        params: [String: JSONValue]? = nil
    ) {
        self.protocolVersion = nativeBridgeProtocol
        self.id = id
        self.method = method
        self.expectedRevision = expectedRevision
        self.params = params
    }
}

public struct DemoProfile: Codable, Equatable, Identifiable, Sendable {
    public let model: String
    public let family: String
    public let controls: Bool
    public var id: String { model }
}

public struct DemoState: Codable, Equatable, Sendable {
    public let revision: Int
    public let demoEnabled: Bool
    public let profile: String?
    public let gainDB: Double
    public let muted: Bool
    public let dimmed: Bool
    public let profiles: [DemoProfile]
    public let controlsEnabled: Bool

    enum CodingKeys: String, CodingKey {
        case revision, profile, muted, dimmed, profiles
        case demoEnabled = "demo_enabled"
        case gainDB = "gain_db"
        case controlsEnabled = "controls_enabled"
    }
}

public struct BridgeFailure: Codable, Equatable, Sendable {
    public let code: String
    public let message: String
}

public struct SelfTestRow: Codable, Equatable, Identifiable, Sendable {
    public let name: String
    public let status: String
    public let detail: String
    public let elapsedMS: Double
    public var id: String { name }

    enum CodingKeys: String, CodingKey {
        case name, status, detail
        case elapsedMS = "elapsed_ms"
    }
}

public struct SelfTestReport: Codable, Equatable, Sendable {
    public let format: String
    public let schema: Int
    public let version: String
    public let platform: String
    public let architecture: String
    public let completedUTC: String
    public let simulated: Bool
    public let status: String
    public let results: [SelfTestRow]
    public let notRun: [String]

    enum CodingKeys: String, CodingKey {
        case format, schema, version, platform, architecture, simulated, status, results
        case completedUTC = "completed_utc"
        case notRun = "not_run"
    }
}

public struct BridgeResponse: Codable, Equatable, Sendable {
    public let format: String
    public let protocolVersion: Int
    public let id: String?
    public let ok: Bool
    public let version: String
    public let capabilities: [String]
    public let state: DemoState
    public let error: BridgeFailure?
    public let report: SelfTestReport?

    enum CodingKeys: String, CodingKey {
        case format, id, ok, version, capabilities, state, error, report
        case protocolVersion = "protocol"
    }

    public func validate(expectedID: String? = nil, expectedVersion: String? = nil) throws {
        guard format == nativeBridgeFormat, protocolVersion == nativeBridgeProtocol else {
            throw BridgeClientError.incompatibleProtocol
        }
        if let expectedID, id != expectedID {
            throw BridgeClientError.unexpectedResponse
        }
        if let expectedVersion, version != expectedVersion {
            throw BridgeClientError.incompatibleVersion
        }
    }
}
