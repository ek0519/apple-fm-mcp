// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "apple-cli",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "apple-cli", targets: ["apple-cli"])
    ],
    targets: [
        .executableTarget(
            name: "apple-cli",
            path: "Sources/apple-cli"
        )
    ]
)
