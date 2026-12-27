import ADAMControllerBridge
import Combine
import Foundation

@MainActor
final class ControllerViewModel: ObservableObject {
    enum Phase: Equatable {
        case idle
        case connecting
        case ready
        case runningChecks
        case failed(String)
    }

    @Published private(set) var phase: Phase = .idle
    @Published private(set) var state: DemoState?
    @Published private(set) var report: SelfTestReport?
    @Published var selectedProfile = "A7V"

    private let client: BridgeClient
    private var operation: Task<Void, Never>?

    init(helperURL: URL) {
        client = BridgeClient(helperURL: helperURL)
    }

    var statusText: String {
        switch phase {
        case .idle: return "Offline · Demo off"
        case .connecting: return "Starting offline helper…"
        case .ready: return state?.demoEnabled == true ? "Demo · No monitor connection" : "Offline · Demo off"
        case .runningChecks: return "Running offline checks…"
        case .failed(let message): return message
        }
    }

    func connect() {
        run(phase: .connecting, method: "hello")
    }

    func retry() {
        client.stop()
        state = nil
        report = nil
        connect()
    }

    func setDemo(_ enabled: Bool) {
        guard let state else { return }
        let method = enabled ? "enable_demo" : "disable_demo"
        let params: [String: JSONValue]? = enabled ? ["profile": .string(selectedProfile)] : nil
        run(method: method, revision: state.revision, params: params)
    }

    func setProfile(_ profile: String) {
        selectedProfile = profile
        guard let state, state.demoEnabled else { return }
        run(
            method: "set_profile",
            revision: state.revision,
            params: ["profile": .string(profile)]
        )
    }

    func step(_ delta: Double) {
        guard let state else { return }
        run(
            method: "step_gain",
            revision: state.revision,
            params: ["delta_db": .number(delta)]
        )
    }

    func setMute(_ enabled: Bool) {
        mutateBoolean("set_mute", enabled)
    }

    func setDim(_ enabled: Bool) {
        mutateBoolean("set_dim", enabled)
    }

    func reset() {
        guard let state else { return }
        run(method: "reset", revision: state.revision)
    }

    func runChecks() {
        run(phase: .runningChecks, method: "self_test")
    }

    func cancel() {
        operation?.cancel()
        operation = nil
        phase = .failed("The operation was cancelled. Retry when ready.")
    }

    func shutdown() {
        operation?.cancel()
        client.stop()
    }

    private func mutateBoolean(_ method: String, _ value: Bool) {
        guard let state else { return }
        run(method: method, revision: state.revision, params: ["value": .bool(value)])
    }

    private func run(
        phase requestedPhase: Phase? = nil,
        method: String,
        revision: Int? = nil,
        params: [String: JSONValue]? = nil
    ) {
        operation?.cancel()
        if let requestedPhase { phase = requestedPhase }
        operation = Task { [weak self] in
            guard let self else { return }
            do {
                let response = try await client.request(
                    method,
                    expectedRevision: revision,
                    params: params
                )
                guard response.ok else {
                    self.phase = .failed(response.error?.message ?? "The helper refused the request.")
                    self.state = response.state
                    return
                }
                self.state = response.state
                if let profile = response.state.profile { self.selectedProfile = profile }
                if let report = response.report { self.report = report }
                self.phase = .ready
            } catch is CancellationError {
                self.phase = .failed("The operation was cancelled. Retry when ready.")
            } catch {
                self.phase = .failed(error.localizedDescription)
            }
        }
    }
}
