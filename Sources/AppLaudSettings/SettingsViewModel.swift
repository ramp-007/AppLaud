import Foundation
import Combine
import AppLaudSettingsKit

@MainActor
final class SettingsViewModel: ObservableObject {
    @Published var settings = AppLaudSettings()
    @Published var apiKeyInput = ""
    @Published var keyStored = false
    @Published var legacyKeyAvailable = false
    @Published var status = AppLaudStatusSnapshot()
    @Published var automationState = LaunchAgentController.State.unknown
    @Published var saveMessage = ""
    @Published var connectionMessage = ""
    @Published var automationMessage = ""
    @Published var migrationMessage = ""
    @Published var keychainMessage = ""
    @Published var isRepairingKeychain = false
    @Published var isSaving = false
    @Published var isLoaded = false
    @Published var isTesting = false
    @Published var isUpdatingAutomation = false

    private let store = SettingsStore()
    private let keychain = KeychainStore()
    private let statusReader = StatusReader()
    private let launchAgent = LaunchAgentController()

    func load() {
        do {
            let loaded = try store.load()
            settings = loaded.settings
            legacyKeyAvailable = loaded.legacyKeyAvailable
            isLoaded = true
        } catch {
            saveMessage = "設定を読み込めませんでした。\(error.localizedDescription)"
        }
        do {
            keyStored = try keychain.exists()
        } catch {
            keychainMessage = "キーチェーンを確認できませんでした。Macのロックを解除してから再試行してください。"
        }
        refreshStatus()
        automationState = launchAgent.state()
    }

    func save() {
        isSaving = true
        defer { isSaving = false }
        do {
            try store.save(settings)
            if !apiKeyInput.isEmpty {
                try keychain.save(apiKeyInput)
                apiKeyInput = ""
                keyStored = true
            }
            saveMessage = "設定を保存しました。"
            legacyKeyAvailable = try store.load().legacyKeyAvailable
            refreshStatus()
        } catch {
            saveMessage = "保存できませんでした。\(error.localizedDescription)"
        }
    }

    func migrateLegacyKey() {
        isSaving = true
        defer { isSaving = false }
        do {
            try store.save(settings)
            let result = try store.migrateLegacyKey(using: keychain)
            legacyKeyAvailable = false
            keyStored = result.migrated || keyStored
            migrationMessage = result.migrated
                ? "APIキーをキーチェーンへ移し、平文ファイルを削除しました。"
                : "平文の設定ファイルを削除しました。APIキーは登録されていません。"
        } catch {
            migrationMessage = "移行できませんでした。平文ファイルは残しています。\(error.localizedDescription)"
        }
    }

    func repairKeychainAccess() {
        isRepairingKeychain = true
        defer { isRepairingKeychain = false }
        do {
            try keychain.repairAccessControl()
            keyStored = true
            keychainMessage = "キーチェーンのアクセス権を修復しました。"
        } catch {
            keychainMessage = "キーチェーンを修復できませんでした。\(error.localizedDescription)"
        }
    }

    func testConnection() {
        isTesting = true
        connectionMessage = ""
        Task {
            defer { isTesting = false }
            do {
                let key = apiKeyInput.isEmpty ? try keychain.load() : apiKeyInput
                try await APIClient().testConnection(
                    baseURL: settings.apiBaseURL,
                    model: settings.apiModel,
                    apiKey: key
                )
                connectionMessage = "接続に成功しました。"
            } catch is URLError {
                connectionMessage = APIConnectionError.network.localizedDescription
            } catch {
                connectionMessage = error.localizedDescription
            }
        }
    }

    func updateAutomation() {
        isUpdatingAutomation = true
        defer { isUpdatingAutomation = false }
        do {
            try store.save(settings)
            try launchAgent.install(settings)
            automationState = .loaded
            automationMessage = "自動取り込みを更新しました。"
            refreshStatus()
        } catch {
            automationMessage = "自動取り込みを更新できませんでした。\(error.localizedDescription)"
        }
    }

    func disableAutomation() {
        isUpdatingAutomation = true
        defer { isUpdatingAutomation = false }
        do {
            try launchAgent.disable()
            automationState = .notLoaded
            automationMessage = "自動取り込みを停止しました。設定は残しています。"
        } catch {
            automationMessage = "自動取り込みを停止できませんでした。\(error.localizedDescription)"
        }
    }

    func refreshStatus() {
        status = statusReader.read(settings)
        automationState = launchAgent.state()
    }
}
