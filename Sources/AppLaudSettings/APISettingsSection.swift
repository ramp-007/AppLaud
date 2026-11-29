import SwiftUI
import AppLaudSettingsKit

struct APISettingsSection: View {
    @EnvironmentObject private var model: SettingsViewModel

    var body: some View {
        Section("API") {
            TextField("接続先URL", text: $model.settings.apiBaseURL)
            TextField("モデル名", text: $model.settings.apiModel)
            SecureField("APIキー", text: $model.apiKeyInput)
            LabeledContent("キーの保存先") {
                Text(model.keyStored ? "macOSキーチェーンに保存済み" : "未登録")
                    .foregroundStyle(model.keyStored ? Color.secondary : Color.orange)
            }
            if model.keyStored {
                Button(model.isRepairingKeychain ? "修復中…" : "アクセス権を修復") { model.repairKeychainAccess() }
                    .disabled(model.isRepairingKeychain)
            }
            if !model.keychainMessage.isEmpty {
                Text(model.keychainMessage)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Text("外部APIはHTTPSのみです。HTTPは127.0.0.1・localhost・::1だけに許可しています。APIキーは画面に再表示しません。")
                .font(.caption)
                .foregroundStyle(.secondary)
            if let message = urlValidationMessage {
                Text(message)
                    .font(.caption)
                    .foregroundStyle(.red)
            }

            if model.legacyKeyAvailable {
                VStack(alignment: .leading) {
                    Text("平文のAPIキー設定が見つかりました。")
                        .foregroundStyle(.orange)
                    Button("キーチェーンへ移行") { model.migrateLegacyKey() }
                        .disabled(model.isSaving || !model.isLoaded)
                    Text(model.migrationMessage)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }

            HStack {
                Button(model.isTesting ? "接続確認中…" : "接続テスト") { model.testConnection() }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.isTesting || model.settings.apiModel.isEmpty)
                if model.isTesting { ProgressView().controlSize(.small) }
            }
            Text(model.connectionMessage)
                .foregroundStyle(model.connectionMessage.hasPrefix("接続に成功") ? Color.green : Color.red)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var urlValidationMessage: String? {
        guard !model.settings.apiBaseURL.isEmpty else { return nil }
        do {
            _ = try APIEndpoint.validate(model.settings.apiBaseURL)
            return nil
        } catch {
            return error.localizedDescription
        }
    }
}
