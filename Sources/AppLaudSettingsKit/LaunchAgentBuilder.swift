import Foundation

public enum LaunchAgentBuilder {
    public static let label = "local.applaud.filemover"
    public static let moverPath = "/Applications/録音取り込み/録音取り込み.app/Contents/MacOS/AppLaudMover"

    public static func propertyList(for settings: AppLaudSettings) throws -> [String: Any] {
        let validated = settings
        try validated.validated()
        let project = URL(fileURLWithPath: AppLaudSettings.expandPath(validated.projectDirectory), isDirectory: true)
        let mover = URL(fileURLWithPath: moverPath)
        let script = project.appendingPathComponent("script/file_mover.sh")
        let config = project.appendingPathComponent("script/config.sh")
        let logs = URL(fileURLWithPath: NSHomeDirectory(), isDirectory: true)
            .appendingPathComponent("Library/Logs/AppLaud", isDirectory: true)
        return [
            "Label": label,
            "ProgramArguments": [
                mover.path,
                script.path,
                "--config",
                config.path
            ],
            "RunAtLoad": false,
            "StartOnMount": true,
            "WatchPaths": ["/Volumes/" + validated.recorderName.trimmingCharacters(in: .whitespacesAndNewlines)],
            "StandardOutPath": logs.appendingPathComponent("filemover.out.log").path,
            "StandardErrorPath": logs.appendingPathComponent("filemover.err.log").path,
            "StandardInPath": "/dev/null",
            "ProcessType": "Background",
            "ThrottleInterval": 30
        ]
    }

    public static func data(for settings: AppLaudSettings) throws -> Data {
        try PropertyListSerialization.data(
            fromPropertyList: propertyList(for: settings),
            format: .xml,
            options: 0
        )
    }
}
