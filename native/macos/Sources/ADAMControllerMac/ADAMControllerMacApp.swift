import Foundation
import SwiftUI

private func helperURL() -> URL {
#if DEBUG
    if let index = CommandLine.arguments.firstIndex(of: "--helper"),
       CommandLine.arguments.indices.contains(index + 1) {
        return URL(fileURLWithPath: CommandLine.arguments[index + 1])
    }
    if let path = ProcessInfo.processInfo.environment["ADAMCTL_PATH"], !path.isEmpty {
        return URL(fileURLWithPath: path)
    }
#endif
    return Bundle.main.bundleURL
        .appendingPathComponent("Contents", isDirectory: true)
        .appendingPathComponent("Helpers", isDirectory: true)
        .appendingPathComponent("adamctl", isDirectory: false)
}

private func appVersion() -> String {
    Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
}

@main
struct ADAMControllerMacApp: App {
    @StateObject private var model = ControllerViewModel(
        helperURL: helperURL(), expectedVersion: appVersion()
    )

    var body: some Scene {
        Window("ADAM Controller Native Preview", id: "main") {
            ContentView(model: model)
        }
        .defaultSize(width: 820, height: 620)
        .windowResizability(.contentMinSize)
    }
}
