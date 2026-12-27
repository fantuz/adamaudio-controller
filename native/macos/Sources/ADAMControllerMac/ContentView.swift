import ADAMControllerBridge
import SwiftUI

struct ContentView: View {
    @ObservedObject var model: ControllerViewModel

    private var state: DemoState? { model.state }
    private var busy: Bool {
        model.phase == .connecting || model.phase == .working || model.phase == .runningChecks
    }
    private var failed: Bool {
        if case .failed = model.phase { return true }
        return false
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            header
            Divider()
            demoControls
            Divider()
            readiness
            Spacer(minLength: 0)
        }
        .padding(24)
        .frame(minWidth: 620, minHeight: 500)
        .task { model.connect() }
        .onDisappear { model.shutdown() }
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 5) {
                Text("ADAM Controller Native Preview")
                    .font(.title2.bold())
                Label(model.statusText, systemImage: statusSymbol)
                    .foregroundStyle(statusColor)
                    .accessibilityIdentifier("connection-status")
            }
            Spacer()
            if busy {
                Button("Cancel", action: model.cancel)
                    .accessibilityHint("Stops the current offline operation")
            } else if case .failed = model.phase {
                Button("Retry", action: model.retry)
                    .keyboardShortcut(.defaultAction)
            }
        }
    }

    private var demoControls: some View {
        GroupBox("Offline Demo") {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Toggle(
                        "Enable Demo data",
                        isOn: Binding(
                            get: { state?.demoEnabled ?? false },
                            set: model.setDemo
                        )
                    )
                    .accessibilityHint("Uses simulated data only and never connects to a monitor")
                    .disabled(failed)
                    Spacer()
                    Picker(
                        "Model",
                        selection: Binding(
                            get: { model.selectedProfile },
                            set: model.setProfile
                        )
                    ) {
                        ForEach(state?.profiles ?? []) { profile in
                            Text(profile.controls ? profile.model : "\(profile.model) · Read only")
                                .tag(profile.model)
                        }
                    }
                    .frame(width: 220)
                    .disabled(state?.demoEnabled != true || failed)
                    .accessibilityIdentifier("demo-profile")
                }

                HStack(spacing: 12) {
                    Button("−0.5 dB") { model.step(-0.5) }
                        .accessibilityLabel("Decrease linked level by 0.5 decibels")
                    Text(String(format: "%+.1f dB", state?.gainDB ?? 0))
                        .font(.system(.title3, design: .monospaced).weight(.semibold))
                        .frame(minWidth: 100)
                        .accessibilityIdentifier("demo-gain")
                    Button("+0.5 dB") { model.step(0.5) }
                        .accessibilityLabel("Increase linked level by 0.5 decibels")
                    Toggle(
                        "Mute",
                        isOn: Binding(
                            get: { state?.muted ?? false },
                            set: model.setMute
                        )
                    )
                    Toggle(
                        "Dim",
                        isOn: Binding(
                            get: { state?.dimmed ?? false },
                            set: model.setDim
                        )
                    )
                    Spacer()
                    Button("Reset", action: model.reset)
                }
                .disabled(state?.controlsEnabled != true || busy || failed)

                if state?.demoEnabled == true && state?.controlsEnabled == false {
                    Label(
                        "This profile is inspection-only. Level, Mute and Dim stay locked.",
                        systemImage: "lock"
                    )
                    .font(.callout)
                    .foregroundStyle(.secondary)
                }
            }
            .padding(8)
        }
    }

    private var readiness: some View {
        GroupBox("Checks & Recovery") {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Eleven synthetic checks; network, audio and hardware remain closed.")
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Run offline checks", action: model.runChecks)
                        .disabled(state == nil || busy || failed)
                        .accessibilityIdentifier("run-offline-checks")
                }
                if let report = model.report {
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 7) {
                            ForEach(report.results) { row in
                                HStack(alignment: .firstTextBaseline) {
                                    Image(systemName: row.status == "PASS" ? "checkmark.circle.fill" : "xmark.circle.fill")
                                        .foregroundStyle(row.status == "PASS" ? .green : .red)
                                    Text(row.name).frame(width: 130, alignment: .leading)
                                    Text(row.detail).foregroundStyle(.secondary)
                                    Spacer()
                                    Text(String(format: "%.1f ms", row.elapsedMS))
                                        .font(.system(.caption, design: .monospaced))
                                }
                            }
                        }
                    }
                    .frame(maxHeight: 210)
                    Text("NOT RUN · \(report.notRun.joined(separator: ", "))")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .padding(8)
        }
    }

    private var statusSymbol: String {
        if case .failed = model.phase { return "exclamationmark.triangle.fill" }
        return state?.demoEnabled == true ? "testtube.2" : "network.slash"
    }

    private var statusColor: Color {
        if case .failed = model.phase { return .red }
        return state?.demoEnabled == true ? .orange : .secondary
    }
}
