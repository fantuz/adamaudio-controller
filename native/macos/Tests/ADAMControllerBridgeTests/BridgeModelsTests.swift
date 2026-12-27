import Foundation
import XCTest
@testable import ADAMControllerBridge

final class BridgeModelsTests: XCTestCase {
    private func helperScript(_ body: String) throws -> URL {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let script = folder.appendingPathComponent("helper")
        try ("#!/bin/sh\n" + body + "\n").write(to: script, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes(
            [.posixPermissions: 0o700], ofItemAtPath: script.path
        )
        addTeardownBlock { try? FileManager.default.removeItem(at: folder) }
        return script
    }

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
        try response.validate(expectedVersion: "4.1.0")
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
        object["protocol"] = 1
        let wrongVersion = try JSONDecoder().decode(
            BridgeResponse.self,
            from: JSONSerialization.data(withJSONObject: object)
        )
        XCTAssertThrowsError(try wrongVersion.validate(expectedVersion: "9.9.9")) { error in
            XCTAssertEqual(error as? BridgeClientError, .incompatibleVersion)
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

    func testTimeoutTerminatesSessionAndRetryDoesNotHang() async throws {
        let helper = try helperScript("read line\nsleep 5")
        let client = BridgeClient(helperURL: helper)
        defer { client.stop() }
        for _ in 0..<2 {
            do {
                _ = try await client.request("hello", timeoutSeconds: 0.1)
                XCTFail("Silent helper unexpectedly answered")
            } catch {
                XCTAssertEqual(error as? BridgeClientError, .timedOut)
            }
        }
    }

    func testCancellationTerminatesSession() async throws {
        let helper = try helperScript("read line\nsleep 5")
        let client = BridgeClient(helperURL: helper)
        defer { client.stop() }
        let request = Task { try await client.request("hello", timeoutSeconds: 5) }
        try await Task.sleep(nanoseconds: 100_000_000)
        request.cancel()
        do {
            _ = try await request.value
            XCTFail("Cancelled helper request unexpectedly answered")
        } catch {
            XCTAssertEqual(error as? BridgeClientError, .cancelled)
        }
    }

    func testAlreadyCancelledRequestNeverLaunchesHelper() async throws {
        let marker = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)
        let helper = try helperScript("touch '\(marker.path)'\nread line")
        let client = BridgeClient(helperURL: helper)
        defer {
            client.stop()
            try? FileManager.default.removeItem(at: marker)
        }
        let gate = AsyncStream<Void>.makeStream()
        let request = Task {
            for await _ in gate.stream { break }
            return try await client.request("hello", timeoutSeconds: 1)
        }
        request.cancel()
        gate.continuation.yield()
        gate.continuation.finish()
        do {
            _ = try await request.value
            XCTFail("Cancelled helper request unexpectedly started")
        } catch {
            XCTAssertTrue(
                error is CancellationError || error as? BridgeClientError == .cancelled,
                "Expected pre-launch cancellation, got \(error)"
            )
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: marker.path))
    }

    func testMalformedReplyAndHelperExitFailClosed() async throws {
        for (body, expected) in [
            // Keep the helper alive after writing so this fixture tests malformed
            // output rather than racing the stdout reader against process exit.
            ("read line\nprintf 'not-json\\n'\nread line", BridgeClientError.malformedResponse),
            ("exit 7", BridgeClientError.helperExited),
        ] {
            let client = BridgeClient(helperURL: try helperScript(body))
            defer { client.stop() }
            do {
                _ = try await client.request("hello", timeoutSeconds: 1)
                XCTFail("Broken helper unexpectedly answered")
            } catch {
                let actual = error as? BridgeClientError
                XCTAssertTrue(
                    actual == expected || (expected == .helperExited && actual == .writeFailed),
                    "Expected \(expected), got \(String(describing: actual))"
                )
            }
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
        if let expected = ProcessInfo.processInfo.environment["ADAM_EXPECTED_VERSION"] {
            try hello.validate(expectedVersion: expected)
        }
        async let firstState = client.request("state")
        async let secondState = client.request("state")
        let states = try await [firstState, secondState]
        XCTAssertEqual(states.map(\.state.revision), [0, 0])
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
