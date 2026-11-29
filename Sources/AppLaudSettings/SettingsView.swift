import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var model: SettingsViewModel

    var body: some View {
        Form {
            Section("録音デバイス") {
                TextField("録音機のボリューム名", text: $model.settings.recorderName)
                TextField("機内の音声フォルダ", text: $model.settings.voiceFilesSubdirectory)
                Text("Macにマウントされたときの名前を入力します。現在の既定値は「NO NAME」です。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            Section("保存先") {
                PathField(title: "音声の保存先", path: $model.settings.audioDestination)
                PathField(title: "Markdownの保存先", path: $model.settings.markdownDestination)
            }

            APISettingsSection()
            AutomationSettingsSection()
            TodayStatusSection()

            Section("詳細設定") {
                PathField(title: "AppLaudのフォルダ", path: $model.settings.projectDirectory)
                TextField("speechバイナリ", text: $model.settings.speechBinary)
                TextField("文字起こしモデル", text: $model.settings.asrModel)
                TextField("無音判定モデル", text: $model.settings.vadModel)
                TextField("Python実行ファイル", text: $model.settings.pythonBinary)
            }
        }
        .formStyle(.grouped)
        .safeAreaInset(edge: .bottom) {
            HStack {
                VStack(alignment: .leading) {
                    Text(model.saveMessage)
                        .foregroundStyle(model.saveMessage.hasPrefix("保存できません") ? Color.red : Color.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer()
                Button("保存") { model.save() }
                    .buttonStyle(.borderedProminent)
                    .disabled(model.isSaving || !model.isLoaded)
            }
            .padding()
            .background(.regularMaterial)
        }
        .task { model.load() }
    }
}
