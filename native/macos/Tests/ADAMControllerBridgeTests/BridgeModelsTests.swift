import Foundation
import XCTest
@testable import ADAMControllerBridge

final class BridgeModelsTests: XCTestCase {
    func testDecodesVersionedFixtureAndIgnoresFutureFields() throws {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "hello", withExtension: "json", subdirectory: "Fixtures"))
        var object = try XCTUnwrap(
            JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
        )
        object["future"] = ["ignored": true]
        let response = try JSONDecoder().decode(
            BridgeResponse.self,
            from: JSONSerialization.data(withJSONObject: object)
        )
        try response.validate(expectedID: "fixture")
        XCTAssertFalse(response.state.demoEnabled)
        XCTAssertEqual(response.state.profiles.map(\.model), ["A7V", "Sub8 PRO"])
        XCTAssertTrue(response.state.profiles[0].controls)
        XCTAssertFalse(response.state.profiles[1].controls)
    }

    func testRejectsWrongSchemaAndRequestUsesSnakeCase() throws {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "hello", withExtension: "json", subdirectory: "Fixtures"))
        var object = try XCTUnwrap(
            JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any]
        )
        object["protocol"] = 99
        let response = try JSONDecoder().decode(
            BridgeResponse.self,
            from: JSONSerialization.data(withJSONObject: object)
        )
        XCTAssertThrowsError(try response.validate()) { error in
            XCTAssertEqual(error as? BridgeClientError, .incompatibleProtocol)
        }

        let request = BridgeRequest(
            id: "r1",
            method: "step_gain",
            expectedRevision: 2,
            params: ["delta_db": .number(-0.5)]
        )
        let encoded = try XCTUnwrap(
            JSONSerialization.jsonObject(with: JSONEncoder().encode(request)) as? [String: Any]
        )
        XCTAssertEqual(encoded["protocol"] as? Int, 1)
        XCTAssertEqual(encoded["expected_revision"] as? Int, 2)
        XCTAssertEqual((encoded["params"] as? [String: Any])?["delta_db"] as? Double, -0.5)
    }

    func testMissingHelperFailsWithoutLaunchingShell() async {
        let client = BridgeClient(
            helperURL: URL(fileURLWithPath: "/private/does-not-exist/adamctl")
        )
        do {
            _ = try await client.request("hello", timeoutSeconds: 0.1)
            XCTFail("Missing helper unexpectedly started")
        } catch {
            XCTAssertEqual(error as? BridgeClientError, .helperMissing)
        }
    }

    func testPackagedHelperIntegrationWhenProvided() async throws {
        guard let path = ProcessInfo.processInfo.environment["ADAMCTL_PATH"], !path.isEmpty else {
            throw XCTSkip("ADAMCTL_PATH is set by the macOS package job")
        }
        let client = BridgeClient(helperURL: URL(fileURLWithPath: path))
        defer { client.stop() }
        let hello = try await client.request("hello")
        try hello.validate()
        let enabled = try await client.request(
            "enable_demo",
            expectedRevision: hello.state.revision,
            params: ["profile": .string("A7V")]
        )
        XCTAssertTrue(enabled.state.controlsEnabled)
        let stepped = try await client.request(
            "step_gain",
            expectedRevision: enabled.state.revision,
            params: ["delta_db": .number(-0.5)]
        )
        XCTAssertEqual(stepped.state.gainDB, -0.5)
    }
}
