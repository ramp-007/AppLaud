import Foundation

public protocol KeychainStoring {
    func load() throws -> String?
    func save(_ value: String) throws
    func delete() throws
}

public struct SettingsLoadResult {
    public let settings: AppLaudSettings
    public let legacyKeyAvailable: Bool
}

public struct LegacyMigrationResult {
    public let migrated: Bool
    public let removedPlaintextFile: Bool
}

public final class SettingsStore {
    private let settingsURL: URL
    private let legacyConfigURL: URL
    private let legacyLLMURL: URL

    public init(
        settingsURL: URL? = nil,
        legacyConfigURL: URL? = nil,
        legacyLLMURL: URL? = nil
    ) {
        let home = URL(fileURLWithPath: NSHomeDirectory(), isDirectory: true)
        let configuredSettingsURL = ProcessInfo.processInfo.environment["APPLAUD_SETTINGS_FILE"]
            .map { URL(fileURLWithPath: $0) }
        self.settingsURL = settingsURL ?? configuredSettingsURL ?? home.appendingPathComponent(".config/applaud/settings.plist")
        self.legacyConfigURL = legacyConfigURL ?? home
            .appendingPathComponent("Documents/project/AppLaud/script/config.sh")
        self.legacyLLMURL = legacyLLMURL ?? home.appendingPathComponent(".config/applaud/llm.env")
    }

    public func load() throws -> SettingsLoadResult {
        if FileManager.default.fileExists(atPath: settingsURL.path) {
            let settings = try PropertyListDecoder().decode(AppLaudSettings.self, from: Data(contentsOf: settingsURL))
            return SettingsLoadResult(
                settings: settings,
                legacyKeyAvailable: legacyKeyAvailable()
            )
        }
        var settings = AppLaudSettings()
        if FileManager.default.fileExists(atPath: legacyConfigURL.path) {
            settings = apply(try LegacyConfigParser.values(at: legacyConfigURL), to: settings)
        }
        if FileManager.default.fileExists(atPath: legacyLLMURL.path) {
            let legacy = try LegacyLLMConfiguration(url: legacyLLMURL)
            if let baseURL = legacy.baseURL, !baseURL.isEmpty { settings.apiBaseURL = baseURL }
            if let model = legacy.model, !model.isEmpty { settings.apiModel = model }
        }
        return SettingsLoadResult(settings: settings, legacyKeyAvailable: legacyKeyAvailable())
    }

    public func save(_ settings: AppLaudSettings) throws {
        try settings.validated()
        let encoder = PropertyListEncoder()
        encoder.outputFormat = .xml
        let data = try encoder.encode(settings)
        try FileManager.default.createDirectory(
            at: settingsURL.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        try data.write(to: settingsURL, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: settingsURL.path)
    }

    public func migrateLegacyKey(using keychain: KeychainStoring) throws -> LegacyMigrationResult {
        guard FileManager.default.fileExists(atPath: legacyLLMURL.path) else {
            return LegacyMigrationResult(migrated: false, removedPlaintextFile: false)
        }
        let legacy = try LegacyLLMConfiguration(url: legacyLLMURL)
        let apiKey = legacy.apiKey
        if let apiKey, !apiKey.isEmpty {
            try keychain.save(apiKey)
        }
        try FileManager.default.removeItem(at: legacyLLMURL)
        return LegacyMigrationResult(
            migrated: apiKey?.isEmpty == false,
            removedPlaintextFile: true
        )
    }

    private func legacyKeyAvailable() -> Bool {
        guard FileManager.default.fileExists(atPath: legacyLLMURL.path),
              let legacy = try? LegacyLLMConfiguration(url: legacyLLMURL) else {
            return false
        }
        return legacy.apiKey?.isEmpty == false
    }

    private func apply(_ values: [String: String], to settings: AppLaudSettings) -> AppLaudSettings {
        var result = settings
        result.recorderName = values["RECORDER_NAME"] ?? result.recorderName
        result.voiceFilesSubdirectory = values["VOICE_FILES_SUBDIR"] ?? result.voiceFilesSubdirectory
        result.audioDestination = values["AUDIO_DEST_DIR"] ?? result.audioDestination
        result.markdownDestination = values["MARKDOWN_OUTPUT_DIR"] ?? result.markdownDestination
        result.speechBinary = values["SPEECH_BIN"] ?? result.speechBinary
        result.asrModel = values["ASR_MODEL"] ?? result.asrModel
        result.vadModel = values["VAD_MODEL"] ?? result.vadModel
        result.pythonBinary = values["PYTHON_BIN"] ?? result.pythonBinary
        return result
    }
}
