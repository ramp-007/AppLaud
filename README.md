# AIボイスレコーダー化アプリ（AppLaud）

AppLaudはUSBボイスレコーダーをMacに接続した際に、音声ファイルを自動的に取り込み、文字起こしと要約を行うmacOS用アプリケーションです。要約は1日1枚の記録メモとしてMarkdownファイルに保存されます。

## 元のプロジェクト

このリポジトリはNaoki Takahashi氏の[nyanko3141592/AppLaud](https://github.com/nyanko3141592/AppLaud)をもとに改変したものです。USB録音機からの自動取り込み、文字起こし・要約、Markdown保存という骨組みは元のプロジェクトによるものです。

主な変更点は次のとおりです。

- 文字起こしをGemini APIからspeech.cppでのローカル実行に変更（[speech.cpp について](#speechcpp-について)）
- 要約の送信先をOpenAI互換APIに変更
- 録音機名・保存先・API接続先を登録する設定GUIを追加
- APIキーの置き場所を環境変数・設定ファイル（平文）からmacOSキーチェーンに変更
- 要約を録音1本ごとの議事録から、1日の流れを追う1日1枚の記録メモに変更
- 取り込みのたびに録音機の時計をMacの時刻に合わせる処理を追加
- 取り込みの進み具合を設定GUIに表示し、終わったら通知する機能を追加
- 要約の接続先が混んでいる（429・502・503）ときに待ってやり直す処理を追加
- 音声の変換・分割を`pydub`から標準ライブラリと`ffmpeg`に変更（Python 3.13以降でも動きます）

## 主な機能

- USBボイスレコーダーのマウントを検知し、WAV・MP3・M4Aを自動で取り込みます
- 文字起こしはspeech.cppでローカル実行します
- 要約はOpenAI互換APIに送信します。音声そのものは外部に送りません
- 録音1本ごとの短いまとめを時刻順に並べ、1日1枚のMarkdownメモにします。まとめの行数は話の量に合わせて増減します（約200字ごとに1行、最大10行）
- 話し声のある録音が2本以上ある日は、その日の流れを日記のように書いた2〜3行も先頭に付けます
- 話し声がほとんどない録音は「ほぼ無音」とだけ書き、まとめに失敗した録音は1日のまとめの材料から外します
- 取り込むたびに録音機の時計をMacの時刻に合わせ、終わったら録音機を取り外します
- 録音機名・保存先・API接続先・モデル名を設定GUIから登録できます
- APIキーはmacOSキーチェーンに保存します。平文ファイルには保存しません
- 外部APIはHTTPSを必須とし、HTTPはループバック接続だけに許可します
- 今日の取り込み件数、最終取り込み時刻、直近のエラー、取り込み中の進み具合（何本中何本目・残りの見込み）をGUIで確認できます。終わるとMacの通知でお知らせします

## 必要なもの

- macOS 14以降
- Xcode Command Line Tools（SwiftUIアプリのビルドに必要）
- Python 3.9以降（macOS付属の`/usr/bin/python3`でも動きます。標準ライブラリだけを使うので、追加のパッケージは要りません）
- ffmpeg（MP3・M4Aの変換に必要）
- speech.cppの`speech`バイナリ（既定では`~/.local/bin/speech`。入れ方は[speech.cpp について](#speechcpp-について)）
- USBストレージとしてマウントされるボイスレコーダー

## 使っている外部ツールとモデル

AppLaudはこれらを同梱しません。利用者が入れたもの、または初回に自動で取ってきたものを呼び出します。

| 名前 | 何に使うか | 出どころ | ライセンス |
| --- | --- | --- | --- |
| speech.cpp | 文字起こしと無音判定をMac上で動かす | [nyosegawa/speech.cpp](https://github.com/nyosegawa/speech.cpp) | MIT |
| cohere-transcribe-2.0（既定） | 文字起こしのモデル | 変換済み: [sakasegawa/cohere-transcribe-2.0-GGUF](https://huggingface.co/sakasegawa/cohere-transcribe-2.0-GGUF)、元: [CohereLabs/cohere-transcribe-2.0](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) | Apache-2.0 |
| reazonspeech-v2（以前の既定。設定で戻せます） | 文字起こしのモデル（日本語専用） | 変換済み: [sakasegawa/reazonspeech-nemo-v2-GGUF](https://huggingface.co/sakasegawa/reazonspeech-nemo-v2-GGUF)、元: [reazon-research/reazonspeech-nemo-v2](https://huggingface.co/reazon-research/reazonspeech-nemo-v2) | Apache-2.0 |
| silero-vad（v6.2） | 話し声のある区間だけを文字起こしに回す | 変換済み: [sakasegawa/silero-vad-GGUF](https://huggingface.co/sakasegawa/silero-vad-GGUF)、元: [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT |
| FFmpeg（`ffmpeg`・`ffprobe`） | MP3・M4AをWAVに変換し、長さを測る | [ffmpeg.org](https://ffmpeg.org/) | LGPL 2.1以降。GPLの部品を入れたビルドはGPL（[説明](https://ffmpeg.org/legal.html)） |
| OpenAI互換API | 文字起こしの文章を要約する。接続先は設定GUIで登録します | 利用者が選んだ接続先 | 接続先の規約によります |

- 設定GUIはSwiftUIで作っています。`Package.swift`に外部のSwiftパッケージはなく、macOSに入っている仕組み（SwiftUI・AppKit・Foundation・Security・Combine）だけを使います。
- Pythonのスクリプトは標準ライブラリだけを使います。`requirements.txt`に書いたパッケージはありません。

## speech.cpp について

speech.cppは、音声の文字起こし・読み上げ・話し声の検出をMac上で動かすコマンドです。AppLaudは文字起こしをこれに任せるので、音声をインターネットに送りません。

### 入れ方

公式の入れ方（macOSはApple Siliconのみ）は次のとおりです。

```sh
curl -fsSL https://raw.githubusercontent.com/nyosegawa/speech.cpp/main/install.sh | sh
```

本体は`~/.local/share/speech.cpp/<版>/`に入り、`~/.local/bin/speech`がそこを指します。新しい版へは`speech update`で更新できます。動作を確かめた版は0.15.0（Apple SiliconのGPU、Metalで実行）です。既定のcohere-transcribe-2.0は0.13.0以降で動きます。

### モデル

モデルは、初めて使うときにHugging Faceから自動で取ってきます。既定の組み合わせでは、cohere-transcribe-2.0が約2.3GB、silero-vadが約1.2MBです（reazonspeech-v2は約0.66GB）。最初の取り込みを待たせたくないときは、先に取っておけます。

```sh
speech pull cohere-transcribe-2.0 silero-vad
```

取ったモデルは`~/Library/Caches/speech.cpp/models`に置かれます（`SPEECH_MODEL_DIR`で変えられます）。一覧は`speech models`で見られます。

### AppLaudからの呼び方

`script/transcribe_summarize.py`が、録音1本ごとに次のように呼びます。

```sh
speech asr cohere-transcribe-2.0 --language ja --vad silero-vad 録音.wav
```

- speech.cppはWAVしか読めないので、MP3・M4Aはffmpegで一時的なWAVに変換してから渡します。
- silero-vadが話し声のある区間だけを認識に回すので、無音の録音は空の結果になります。
- 1時間を超える録音だけ、分けてから渡します。

### モデルの切り替え

- 文字起こしのモデルは、設定GUIの「文字起こしモデル」で変えます（例: `reazonspeech-v2`に戻す）。`speech models`で用途（task）が`recognition`の名前なら指定できます。
- 設定GUIで保存した値（`~/.config/applaud/settings.plist`）は`script/config.sh`の`ASR_MODEL`より優先されます。`config.sh`の値は、設定ファイルがないときの既定です。
- 言語（`ASR_LANGUAGE`、既定は`ja`）は設定GUIになく、`script/config.sh`だけで変えます。
- `speech`の場所（「speechバイナリ」）と無音判定のモデル（「無音判定モデル」）も設定GUIで変えられます。

### モデルを選んだ理由

既定をreazonspeech-v2からcohere-transcribe-2.0に替えた理由は、実際の録音で比べた記録[docs/asr-model-comparison.md](docs/asr-model-comparison.md)に書いてあります。モデルを比べる道具は`script/asr_bench/bench.py`（標準ライブラリだけで動きます）にあります。使い方も同じ記録にあります。

## セットアップ

### 1. Pythonの仮想環境

```sh
python3 -m venv .venv
```

設定GUIの「Python実行ファイル」は、既定でこの`.venv`のPythonを使います。

### 2. 設定GUIをビルドしてインストール

```sh
./scripts/build_settings_app.sh --install
open -a "AppLaud Settings"
```

設定GUIで次を登録します。

- 録音機のボリューム名
- 録音機内の音声フォルダ
- 音声の保存先
- Markdownの保存先
- API接続先URL
- モデル名
- APIキー（SecureField。キーチェーンに保存されます）

「更新して有効化」を押すと、LaunchAgentの監視対象・スクリプトパス・設定パス・ログパスが現在の設定で更新されます。

### 3. 既存の平文設定を移行

古い`~/.config/applaud/llm.env`がある場合、設定GUIの「キーチェーンへ移行」を押します。キーチェーンへの保存が成功した後にのみ、平文ファイルを削除します。

コマンドから移行するときは、次を実行します。

```sh
"/Applications/AppLaud Settings.app/Contents/MacOS/AppLaudSettings" --migrate-legacy
```

## 設定の保存先

| 値 | 保存先 |
| --- | --- |
| 録音機名・保存先・API URL・モデル名 | `~/.config/applaud/settings.plist`（権限600） |
| APIキー | macOSキーチェーン（service `local.applaud.llm`、account `default`。設定アプリと`security`のみアクセス許可） |
| 自動取り込みの定義 | `~/Library/LaunchAgents/local.applaud.filemover.plist` |
| 処理ログ | `~/Library/Logs/AppLaud/` |

実際の接続先URL・モデル名・APIキーをGitHubへコミットしないでください。

## 使い方

1. 設定GUIで自動取り込みを有効にしてください
2. 録音を停止して電源を切り、データ通信対応のUSBケーブルでMacへ直接接続してください
3. 録音機がUSBストレージとしてマウントされるのを待ってください
4. AppLaudが音声を移動し、文字起こし・要約・Markdown保存を行います
5. 設定GUIの「今日の取り込み」で結果を確認してください

充電だけできるケーブルや、MacがUSB機器として認識しない接続では取り込めません。

### 録音機の時計

録音の名前（`YYYY-MM-DD-HH-MM-SS`）は録音機の時計で付き、日次メモの時刻はこの名前から取る。録音機は工場の時間帯のまま届くことがあり、1時間ずれていた例がある（日本より1時間遅い時間帯と同じずれ）。

- AppLaudは、音声を移し終えたら、録音機の`TXT設定.txt`の`TIME:`の行をMacの時刻に書き換え、録音機を取り外す。録音機は抜いたあとに時刻を読み込む。つなぐたびに合わせるので、少しずつの狂いも直る。
- 初めて使うときは、Macの時計を見ながら時刻を声に出して録音し、取り込まれたメモの時刻と比べて確かめる。
- 録音の名前が今より先の時刻になっていたら、ログに「録音機の時計が進んでいます」と出す。遅れている場合は自動では見分けられない。
- 時計を合わせる前に作ったメモの時刻はずれたまま残る。

## 開発と検査

```sh
./scripts/check.sh
```

Swiftの全テスト、リリースビルド、設定GUIのビルド、シェル構文の検査、Pythonのコンパイルとテストを実行します。

## 設計

設定GUI、キーチェーン、LaunchAgent、API接続の境界は`docs/settings-gui.md`に書いてあります。

## ライセンス

MIT Licenseです。著作権表示（Copyright (c) 2025 Naoki Takahashi）とライセンス本文は[LICENSE](LICENSE)に元のまま残しています。
