// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "CCBlindBar",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "CCBlindBar", path: "Sources/CCBlindBar")
    ]
)
