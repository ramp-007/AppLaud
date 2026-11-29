# 設定GUIとAPIキー管理

## 目的

録音デバイスの接続状態と保存先、API接続をGUIから登録できるようにする。APIキーを平文ファイルに残さず、外部通信をHTTPSに限定する。

## 構成

```mermaid
flowchart LR
    A[AppLaud Settings] --> B[settings.plist\n権限600]
    A --> C[macOSキーチェーン\nAPIキー]
    A --> D[LaunchAgent]
    D --> E[file_mover.sh]
    E --> F[config.sh]
    F --> B
    E --> G[transcribe_summarize.py]
    G --> C
    G --> H[OpenAI互換API]
```

- `AppLaudSettingsKit`は設定の検証、plist保存、旧設定の解析、LaunchAgent生成を担当する。
- `AppLaudSettings`はSwiftUI画面、キーチェーン操作、接続テスト、当日状況表示を担当する。
- `config.sh`は`settings.plist`を環境変数へ展開する。APIキーは読み込まない。
- PythonはAPIキーが必要になると、キーチェーンから取得する。値はログや設定ファイルへ書かない。

## データの形

```text
AppLaudSettings
  recorderName
  voiceFilesSubdirectory
  audioDestination
  markdownDestination
  apiBaseURL
  apiModel
  projectDirectory
  speechBinary
  asrModel
  vadModel
  pythonBinary
```

APIキーはこの構造体に含めない。キーチェーンとのやり取りは`KeychainStoring`という境界に分離し、テストでは偽のキーチェーンを使う。

## 安全性

- APIキーは`SecureField`で入力し、キーチェーンに保存する。読み取りを許可するのは設定アプリと`/usr/bin/security`だけに限定する。
- 外部APIはHTTPSを必須とする。HTTPは`127.0.0.1`・`localhost`・`::1`だけに許可する。
- URLにユーザー名・パスワード・クエリ・フラグメントを許可しない。
- 設定plistは権限600で原子書き込みする。
- 起動時はAPIキーの有無だけを属性で確かめ、値は読まない。設定アプリを作り直しても、起動のたびにキーチェーンのパスワードを聞かれない。
- 設定の読み込みが終わるまで「保存」「更新して有効化」「キーチェーンへ移行」を押せなくし、初期値で上書きしない。
- 接続テストはエフェメラルなURLSessionを使い、キャッシュに本文を残さない。
- 旧`llm.env`からの移行は、キーチェーン保存が成功した後でのみ平文ファイルを削除する。

## 移行

1. 既存の`config.sh`から録音機名・保存先・実行ファイルを読み込む。
2. 既存の`llm.env`からAPI URL・モデル名・APIキーを読み込む。
3. 通常設定を`settings.plist`へ保存する。
4. APIキーをキーチェーンへ保存する。
5. 成功した場合だけ`llm.env`を削除する。

失敗した場合は平文ファイルを残し、GUIに警告を表示する。APIキーの値は表示しない。

## LaunchAgent

設定GUIは`~/Library/LaunchAgents/local.applaud.filemover.plist`を生成し、`launchctl bootstrap`で有効化する。`WatchPaths`は`/Volumes/<録音機名>`で、あわせて`StartOnMount`を有効にし、どのボリュームがつながっても起動する。FAT32の録音機は名前が大文字でマウントされ（例：設定は`AppLaudREC`、実際は`APPLAUDREC`）、`WatchPaths`だけでは起動しないことがあったため。録音機が無ければ`file_mover.sh`は何もせず終える。`ProgramArguments`は`/Applications/録音取り込み/録音取り込み.app`→`file_mover.sh --config <設定パス>`となる。内部アプリのファイル名・表示名から`AppLaud`を外し、Spotlightで設定GUIと混同されないようにする。

## 検討した代替案

| 案 | 判断 | 理由 |
|---|---|---|
| SwiftUI + macOS標準フレームワーク | 採用 | 追加パッケージなしでネイティブに動き、Keychain・LaunchAgent・ファイルパネルを標準で使える |
| Python Tkinter | 見送り | Python標準だが、venvにTkが含まれない環境があり、macOSらしいファイル選択やキーチェーン連携が弱い |
| Web UI / Electron | 見送り | ローカルHTTPサーバーや大きな依存を持ち込む必要がある。今回の設定変更には過剰 |

## 戻し方

- 設定GUIを閉じるだけで、処理スクリプトには影響しない。
- 自動取り込みはGUIの「停止」で止められる。設定ファイルとキーチェーンは残る。
- APIキーはキーチェーンから削除できる。通常設定は`settings.plist`を削除すると旧`config.sh`の既定値へ戻る。

## 正本

- 画面と処理の正本は`Sources/AppLaudSettings`と`Sources/AppLaudSettingsKit`
- 設定手順の正本は`README.md`
- 検査の正本は`scripts/check.sh`
