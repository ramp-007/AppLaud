// swift-tools-version: 5.9

import PackageDescription

let package = Package(
    name: "AppLaudSettings",
    platforms: [.macOS(.v14)],
    products: [
        .library(name: "AppLaudSettingsKit", targets: ["AppLaudSettingsKit"]),
        .executable(name: "AppLaudSettings", targets: ["AppLaudSettings"])
    ],
    targets: [
        .target(name: "AppLaudSettingsKit"),
        .executableTarget(name: "AppLaudSettings", dependencies: ["AppLaudSettingsKit"]),
        .testTarget(name: "AppLaudSettingsTests", dependencies: ["AppLaudSettingsKit"])
    ]
)
