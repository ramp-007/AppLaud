import Foundation

public struct AppLaudSettings: Codable, Equatable {
    public var schemaVersion: Int
    public var recorderName: String
    public var voiceFilesSubdirectory: String
    public var audioDestination: String
    public var markdownDestination: String
    public var apiBaseURL: String
    public var apiModel: String
    public var projectDirectory: String
    public var speechBinary: String
    public var asrModel: String
    public var vadModel: String
    public var pythonBinary: String

    public init(
        schemaVersion: Int = 1,
        recorderName: String = "NO NAME",
        voiceFilesSubdirectory: String = "RECORD",
        audioDestination: String = Self.defaultPath("Documents/AppLaud-audio"),
        markdownDestination: String = Self.defaultPath("Documents/AppLaud-notes"),
        apiBaseURL: String = "http://127.0.0.1:1234/v1",
        apiModel: String = "",
        projectDirectory: String = Self.defaultPath("Documents/project/AppLaud"),
        speechBinary: String = Self.defaultPath(".local/bin/speech"),
        asrModel: String = "cohere-transcribe-2.0",
        vadModel: String = "silero-vad",
        pythonBinary: String = Self.defaultPath("Documents/project/AppLaud/.venv/bin/python3")
    ) {
        self.schemaVersion = schemaVersion
        self.recorderName = recorderName
        self.voiceFilesSubdirectory = voiceFilesSubdirectory
        self.audioDestination = audioDestination
        self.markdownDestination = markdownDestination
        self.apiBaseURL = apiBaseURL
        self.apiModel = apiModel
        self.projectDirectory = projectDirectory
        self.speechBinary = speechBinary
        self.asrModel = asrModel
        self.vadModel = vadModel
        self.pythonBinary = pythonBinary
    }

    public func validated() throws {
        guard schemaVersion == 1 else {
            throw SettingsValidationError.unsupportedSchema
        }
        let recorder = recorderName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !recorder.isEmpty, recorder != ".", recorder != "..", !recorder.contains("/") else {
            throw SettingsValidationError.invalidRecorderName
        }
        let subdirectory = voiceFilesSubdirectory.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !subdirectory.hasPrefix("/"), !subdirectory.contains("\\") else {
            throw SettingsValidationError.invalidSubdirectory
        }
        let components = subdirectory.split(separator: "/")
        guard !components.contains("..") else {
            throw SettingsValidationError.invalidSubdirectory
        }
        for path in [audioDestination, markdownDestination, projectDirectory, speechBinary, pythonBinary] {
            guard Self.expandPath(path).hasPrefix("/") else {
                throw SettingsValidationError.invalidPath(path)
            }
        }
        guard !asrModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              !vadModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw SettingsValidationError.emptyModel
        }
        _ = try APIEndpoint.validate(apiBaseURL)
        guard !apiModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw SettingsValidationError.emptyModel
        }
    }

    public static func expandPath(_ path: String) -> String {
        let trimmed = path.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed == "~" {
            return NSHomeDirectory()
        }
        if trimmed.hasPrefix("~/") {
            return NSHomeDirectory() + "/" + String(trimmed.dropFirst(2))
        }
        return (trimmed as NSString).standardizingPath
    }

    public static func defaultPath(_ suffix: String) -> String {
        NSHomeDirectory() + "/" + suffix
    }
}

public enum SettingsValidationError: LocalizedError {
    case unsupportedSchema
    case invalidRecorderName
    case invalidSubdirectory
    case invalidPath(String)
    case emptyModel

    public var errorDescription: String? {
        switch self {
        case .unsupportedSchema:
            return "設定ファイルの形式が新しいです。"
        case .invalidRecorderName:
            return "録音機名を確認してください。空文字やスラッシュは使えません。"
        case .invalidSubdirectory:
            return "機内サブディレクトリは、上のフォルダへ戻らない相対パスにしてください。"
        case .invalidPath:
            return "保存先や実行ファイルのパスを確認してください。"
        case .emptyModel:
            return "モデル名を入力してください。"
        }
    }
}

public enum APIEndpoint {
    public static func validate(_ rawValue: String) throws -> URL {
        let raw = rawValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let components = URLComponents(string: raw),
              let scheme = components.scheme?.lowercased(),
              let host = components.host,
              !host.isEmpty else {
            throw APIValidationError.invalidURL
        }
        guard components.user == nil, components.password == nil,
              components.query == nil, components.fragment == nil else {
            throw APIValidationError.unsafeURL
        }
        if scheme == "http" {
            guard isLoopback(host) else {
                throw APIValidationError.plaintextNotAllowed
            }
        } else if scheme != "https" {
            throw APIValidationError.invalidURL
        }
        guard let url = components.url else {
            throw APIValidationError.invalidURL
        }
        return url
    }

    private static func isLoopback(_ host: String) -> Bool {
        let normalized = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        return normalized == "localhost" || normalized == "127.0.0.1" || normalized == "::1"
    }
}

public enum APIValidationError: LocalizedError {
    case invalidURL
    case unsafeURL
    case plaintextNotAllowed

    public var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "API接続先をURLの形式で入力してください。"
        case .unsafeURL:
            return "URLにユーザー名・パスワード・クエリ・フラグメントは使えません。"
        case .plaintextNotAllowed:
            return "外部APIはHTTPSにしてください。HTTPはこのMac内の接続だけに許可しています。"
        }
    }
}
