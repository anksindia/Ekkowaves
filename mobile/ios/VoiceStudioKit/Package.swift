// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "EkkoWavesKit",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "EkkoWavesKit", targets: ["EkkoWavesKit"])],
    targets: [
        .target(name: "EkkoWavesKit"),
        .testTarget(name: "EkkoWavesKitTests", dependencies: ["EkkoWavesKit"])
    ],
    swiftLanguageModes: [.v6]
)
