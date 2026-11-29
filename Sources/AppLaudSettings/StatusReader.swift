import Foundation
import AppLaudSettingsKit

struct AppLaudStatusSnapshot: Equatable {
    var todayAudioCount = 0
    var todayMarkdownCount = 0
    var lastImport: Date?
    var recorderMounted = false
    var lastFailure: String?
    var progress: ImportProgress?
}

struct StatusReader {
    func read(_ settings: AppLaudSettings, now: Date = Date()) -> AppLaudStatusSnapshot {
        let day = Self.dayFormatter.string(from: now)
        let compactDay = Self.compactDayFormatter.string(from: now)
        let audioDirectory = URL(fileURLWithPath: AppLaudSettings.expandPath(settings.audioDestination), isDirectory: true)
        let markdownDirectory = URL(fileURLWithPath: AppLaudSettings.expandPath(settings.markdownDestination), isDirectory: true)
        let project = URL(fileURLWithPath: AppLaudSettings.expandPath(settings.projectDirectory), isDirectory: true)
        let logURL = project.appendingPathComponent("debug/processed_log.jsonl")
        var result = AppLaudStatusSnapshot()
        result.todayAudioCount = countAudioFiles(in: audioDirectory, prefix: day)
        result.todayMarkdownCount = countMarkdownFiles(in: markdownDirectory, prefix: compactDay)
        result.recorderMounted = FileManager.default.fileExists(
            atPath: "/Volumes/" + settings.recorderName.trimmingCharacters(in: .whitespacesAndNewlines)
        )
        if let data = try? Data(contentsOf: logURL.deletingLastPathComponent().appendingPathComponent("progress.json")) {
            result.progress = ImportProgress.parse(data, now: now)
        }
        if let text = try? String(contentsOf: logURL, encoding: .utf8) {
            for line in text.split(whereSeparator: \.isNewline).suffix(500) {
                guard let data = line.data(using: .utf8),
                      let entry = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    continue
                }
                if let processedAt = entry["processed_at"] as? String,
                   let date = Self.timestampFormatter.date(from: processedAt) {
                    result.lastImport = date
                }
                let status = entry["status"] as? String ?? ""
                result.lastFailure = status.contains("failure") ? failureLabel(status) : nil
            }
        }
        return result
    }

    private func countAudioFiles(in directory: URL, prefix: String) -> Int {
        countFiles(in: directory, prefix: prefix, extensions: ["wav", "mp3", "m4a"])
            + countFiles(in: directory.appendingPathComponent("done"), prefix: prefix, extensions: ["wav", "mp3", "m4a"])
    }

    private func countMarkdownFiles(in directory: URL, prefix: String) -> Int {
        countFiles(in: directory, prefix: prefix, extensions: ["md"])
    }

    private func countFiles(in directory: URL, prefix: String, extensions: [String]) -> Int {
        guard let files = try? FileManager.default.contentsOfDirectory(
            at: directory,
            includingPropertiesForKeys: nil
        ) else { return 0 }
        return files.filter { file in
            file.lastPathComponent.hasPrefix(prefix) && extensions.contains(file.pathExtension.lowercased())
        }.count
    }

    private func failureLabel(_ status: String) -> String {
        switch status {
        case "transcribe_failure": return "文字起こしに失敗しました。"
        case "summary_failure": return "要約に失敗しました。"
        case "move_to_done_failure": return "完了フォルダへの移動に失敗しました。"
        default: return "直近の取り込みでエラーがありました。"
        }
    }

    private static let dayFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter
    }()

    private static let compactDayFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyyMMdd"
        return formatter
    }()

    private static let timestampFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS"
        return formatter
    }()
}
