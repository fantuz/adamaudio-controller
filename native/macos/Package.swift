// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "ADAMControllerNative",
    platforms: [.macOS(.v15)],
    products: [
        .library(name: "ADAMControllerBridge", targets: ["ADAMControllerBridge"]),
        .executable(name: "ADAMControllerMac", targets: ["ADAMControllerMac"]),
    ],
    targets: [
        .target(
            name: "ADAMControllerBridge",
            path: "Sources/ADAMControllerBridge"
        ),
        .executableTarget(
            name: "ADAMControllerMac",
            dependencies: ["ADAMControllerBridge"],
            path: "Sources/ADAMControllerMac"
        ),
        .testTarget(
            name: "ADAMControllerBridgeTests",
            dependencies: ["ADAMControllerBridge"],
            path: "Tests/ADAMControllerBridgeTests",
            resources: [.copy("Fixtures")]
        ),
    ]
)
