import Foundation
import AppLaudSettingsKit

final class LaunchAgentController {
    enum State: Equatable {
        case loaded
        case notLoaded
        case unknown
    }

    func state() -> State {
        do {
            try run(["print", target])
            return .loaded
        } catch {
            return .notLoaded
        }
    }

    func install(_ settings: AppLaudSettings) throws {
        let data = try LaunchAgentBuilder.data(for: settings)
        let url = URL(fileURLWithPath: NSHomeDirectory())
            .appendingPathComponent("Library/LaunchAgents/\(LaunchAgentBuilder.label).plist")
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        try data.write(to: url, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: url.path)
        _ = try? run(["bootout", target])
        try run(["bootstrap", "gui/\(getuid())", url.path])
    }

    func disable() throws {
        do {
            try run(["bootout", target])
        } catch let bootoutError {
            let stillLoaded: Bool
            do {
                try run(["print", target])
                stillLoaded = true
            } catch {
                stillLoaded = false
            }
            if stillLoaded {
                throw bootoutError
            }
        }
    }

    private var target: String {
        "gui/\(getuid())/\(LaunchAgentBuilder.label)"
    }

    @discardableResult
    private func run(_ arguments: [String]) throws -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        process.arguments = arguments
        let output = Pipe()
        process.standardOutput = output
        process.standardError = output
        try process.run()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            throw LaunchAgentError.commandFailed(process.terminationStatus)
        }
        return process.terminationStatus
    }
}

enum LaunchAgentError: LocalizedError {
    case commandFailed(Int32)

    var errorDescription: String? {
        switch self {
        case .commandFailed:
            return "LaunchAgentの操作に失敗しました。"
        }
    }
}
