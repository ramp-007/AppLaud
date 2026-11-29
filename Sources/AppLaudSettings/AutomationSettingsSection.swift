import SwiftUI
import AppLaudSettingsKit

struct AutomationSettingsSection: View {
    @EnvironmentObject private var model: SettingsViewModel

    var body: some View {
        Section("自動取り込み") {
            LabeledContent("LaunchAgent") {
                Text(stateText)
                    .foregroundStyle(model.automationState == .loaded ? Color.green : Color.secondary)
            }
            HStack {
                Button("更新して有効化") { model.updateAutomation() }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.isUpdatingAutomation || !model.isLoaded)
                Button("停止") { model.disableAutomation() }
                    .disabled(model.isUpdatingAutomation)
                if model.isUpdatingAutomation { ProgressView().controlSize(.small) }
            }
            Text("録音機の接続監視、スクリプトの場所、ログの場所を現在の設定で書き換えます。")
                .font(.caption)
                .foregroundStyle(.secondary)
            Text(model.automationMessage)
                .foregroundStyle(model.automationMessage.hasPrefix("自動取り込みを更新できません") || model.automationMessage.hasPrefix("自動取り込みを停止できません") ? Color.red : Color.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var stateText: String {
        switch model.automationState {
        case .loaded: return "有効"
        case .notLoaded: return "停止中"
        case .unknown: return "確認できません"
        }
    }
}
