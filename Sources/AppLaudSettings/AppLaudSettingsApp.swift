import Darwin
import SwiftUI
import AppLaudSettingsKit

@main
struct AppLaudSettingsApp: App {
    @StateObject private var model = SettingsViewModel()

    init() {
        if CommandLine.arguments.contains("--migrate-legacy") {
            do {
                let store = SettingsStore()
                let loaded = try store.load()
                try store.save(loaded.settings)
                _ = try store.migrateLegacyKey(using: KeychainStore())
                exit(0)
            } catch {
                FileHandle.standardError.write(Data("移行に失敗しました: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
        if CommandLine.arguments.contains("--repair-keychain-acl") {
            do {
                try KeychainStore().repairAccessControl()
                exit(0)
            } catch {
                FileHandle.standardError.write(Data("キーチェーンの修復に失敗しました: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
        if CommandLine.arguments.contains("--install-automation") {
            do {
                let store = SettingsStore()
                let loaded = try store.load()
                try LaunchAgentController().install(loaded.settings)
                exit(0)
            } catch {
                FileHandle.standardError.write(Data("自動取り込みの更新に失敗しました: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    var body: some Scene {
        WindowGroup("AppLaud 設定") {
            SettingsView()
                .environmentObject(model)
                .frame(minWidth: 760, minHeight: 860)
        }
        .defaultSize(width: 820, height: 940)
    }
}
