import XCTest
@testable import AppLaudSettingsKit

final class AppLaudSettingsTests: XCTestCase {
    func testHTTPSRequiredExceptLoopback() throws {
        XCTAssertEqual(try APIEndpoint.validate("https://example.com/v1").scheme, "https")
        XCTAssertEqual(try APIEndpoint.validate("http://127.0.0.1:1234/v1").scheme, "http")
        XCTAssertEqual(try APIEndpoint.validate("http://localhost:1234/v1").host, "localhost")
        XCTAssertEqual(try APIEndpoint.validate("http://[::1]:1234/v1").host, "::1")
        XCTAssertThrowsError(try APIEndpoint.validate("http://example.com/v1"))
        XCTAssertThrowsError(try APIEndpoint.validate("ftp://example.com/v1"))
    }

    func testRejectsCredentialsQueryAndFragment() {
        XCTAssertThrowsError(try APIEndpoint.validate("https://" + "user:pass" + "@example.com/v1"))
        XCTAssertThrowsError(try APIEndpoint.validate("https://example.com/v1?api_key=secret"))
        XCTAssertThrowsError(try APIEndpoint.validate("https://example.com/v1#secret"))
    }

    func testRecorderAndSubdirectoryValidation() throws {
        var settings = AppLaudSettings(apiModel: "test-model")
        try settings.validated()
        settings.recorderName = "../RECORDER"
        XCTAssertThrowsError(try settings.validated())
        settings.recorderName = "RECORDER"
        settings.voiceFilesSubdirectory = "../RECORD"
        XCTAssertThrowsError(try settings.validated())
        settings.voiceFilesSubdirectory = "RECORD/2026"
        try settings.validated()
    }

    func testLegacyParserHandlesQuotedHashWithoutExecutingCommands() throws {
        let directory = temporaryDirectory()
        let config = directory.appendingPathComponent("llm.env")
        let marker = directory.appendingPathComponent("executed")
        try """
        export LLM_BASE_URL="https://example.com/v1"
        export LLM_MODEL='test-model'
        export LLM_API_KEY="test#key"
        touch \(marker.path)
        """.write(to: config, atomically: true, encoding: .utf8)
        let values = try LegacyConfigParser.values(at: config)
        XCTAssertEqual(values["LLM_BASE_URL"], "https://example.com/v1")
        XCTAssertEqual(values["LLM_MODEL"], "test-model")
        XCTAssertEqual(values["LLM_API_KEY"], "test#key")
        XCTAssertFalse(FileManager.default.fileExists(atPath: marker.path))
    }

    func testLaunchAgentUsesCurrentSettings() throws {
        var settings = AppLaudSettings(apiModel: "test-model")
        settings.recorderName = "RECORDER"
        settings.projectDirectory = "/tmp/AppLaud"
        let plist = try LaunchAgentBuilder.propertyList(for: settings)
        XCTAssertEqual(plist["Label"] as? String, LaunchAgentBuilder.label)
        XCTAssertEqual(plist["WatchPaths"] as? [String], ["/Volumes/RECORDER"])
        XCTAssertEqual(plist["StartOnMount"] as? Bool, true)
        let arguments = plist["ProgramArguments"] as? [String]
        XCTAssertEqual(arguments?.first, LaunchAgentBuilder.moverPath)
        XCTAssertEqual(arguments?.last, "/tmp/AppLaud/script/config.sh")
        XCTAssertEqual(plist["RunAtLoad"] as? Bool, false)
    }

    func testMigrationDeletesPlaintextOnlyAfterKeychainSave() throws {
        let directory = temporaryDirectory()
        let settingsURL = directory.appendingPathComponent("settings.plist")
        let legacyURL = directory.appendingPathComponent("llm.env")
        try """
        LLM_BASE_URL="https://example.com/v1"
        LLM_MODEL="test-model"
        LLM_API_KEY="test-secret"
        """.write(to: legacyURL, atomically: true, encoding: .utf8)
        let store = SettingsStore(
            settingsURL: settingsURL,
            legacyConfigURL: directory.appendingPathComponent("missing.sh"),
            legacyLLMURL: legacyURL
        )
        let failingKeychain = FakeKeychain(shouldFail: true)
        XCTAssertThrowsError(try store.migrateLegacyKey(using: failingKeychain))
        XCTAssertTrue(FileManager.default.fileExists(atPath: legacyURL.path))

        let keychain = FakeKeychain(shouldFail: false)
        let result = try store.migrateLegacyKey(using: keychain)
        XCTAssertTrue(result.migrated)
        XCTAssertTrue(result.removedPlaintextFile)
        XCTAssertEqual(keychain.savedValue, "test-secret")
        XCTAssertFalse(FileManager.default.fileExists(atPath: legacyURL.path))
    }

    func testSettingsFileNeverContainsAPIKey() throws {
        let directory = temporaryDirectory()
        let settingsURL = directory.appendingPathComponent("settings.plist")
        let store = SettingsStore(
            settingsURL: settingsURL,
            legacyConfigURL: directory.appendingPathComponent("missing.sh"),
            legacyLLMURL: directory.appendingPathComponent("missing.env")
        )
        var settings = AppLaudSettings(apiModel: "test-model")
        settings.apiBaseURL = "https://example.com/v1"
        try store.save(settings)
        let text = try String(contentsOf: settingsURL, encoding: .utf8)
        XCTAssertFalse(text.contains("apiKey"))
        XCTAssertFalse(text.contains("test-secret"))
        let loaded = try store.load().settings
        XCTAssertEqual(loaded, settings)
    }

    private func temporaryDirectory() -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try! FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }
        return url
    }
}

private final class FakeKeychain: KeychainStoring {
    var savedValue: String?
    private let shouldFail: Bool

    init(shouldFail: Bool) {
        self.shouldFail = shouldFail
    }

    func load() throws -> String? { savedValue }

    func save(_ value: String) throws {
        if shouldFail { throw KeychainTestError.failed }
        savedValue = value
    }

    func delete() throws { savedValue = nil }
}

private enum KeychainTestError: Error {
    case failed

    func testImportProgressSummaryAndStaleness() throws {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        let now = formatter.date(from: "2026-11-29T04:00:00")!
        let json = #"{"state":"running","total":29,"done":11,"current":"x","stage":"文字起こし","remaining_minutes":40,"updated_at":"2026-11-29T03:59:00"}"#
        let progress = try XCTUnwrap(ImportProgress.parse(Data(json.utf8), now: now))
        XCTAssertTrue(progress.running)
        XCTAssertEqual(progress.summary, "12/29 本目（文字起こし）・残り約40分")
        let stale = try XCTUnwrap(ImportProgress.parse(Data(json.utf8), now: now.addingTimeInterval(2 * 60 * 60)))
        XCTAssertFalse(stale.running)
        let finished = #"{"state":"finished","total":2,"done":2,"updated_at":"2026-11-29T03:59:00"}"#
        XCTAssertFalse(try XCTUnwrap(ImportProgress.parse(Data(finished.utf8), now: now)).running)
        XCTAssertNil(ImportProgress.parse(Data("{}".utf8), now: now))
    }
}
