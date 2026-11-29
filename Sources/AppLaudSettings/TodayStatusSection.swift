import SwiftUI
import AppLaudSettingsKit

struct TodayStatusSection: View {
    @EnvironmentObject private var model: SettingsViewModel

    var body: some View {
        Section("今日の取り込み") {
            LabeledContent("録音機") {
                Text(model.status.recorderMounted ? "マウント済み" : "未マウント")
                    .foregroundStyle(model.status.recorderMounted ? Color.green : Color.orange)
            }
            if let progress = model.status.progress, progress.running {
                LabeledContent("取り込み中") {
                    VStack(alignment: .trailing) {
                        Text(progress.summary)
                        ProgressView(value: progress.fraction).frame(width: 160)
                    }
                }
            }
            LabeledContent("今日の音声") {
                Text("\(model.status.todayAudioCount)件")
            }
            LabeledContent("今日のMarkdown") {
                Text("\(model.status.todayMarkdownCount)件")
            }
            LabeledContent("最終取り込み") {
                Text(lastImportText)
            }
            if let failure = model.status.lastFailure {
                LabeledContent("直近のエラー") {
                    Text(failure).foregroundStyle(.red)
                }
            }
            Button("最新を表示") { model.refreshStatus() }
        }
        .task {
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(15))
                model.refreshStatus()
            }
        }
    }

    private var lastImportText: String {
        guard let date = model.status.lastImport else { return "記録なし" }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ja_JP")
        formatter.dateStyle = .medium
        formatter.timeStyle = .short
        return formatter.string(from: date)
    }
}
