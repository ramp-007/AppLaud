#!/bin/zsh

# --- 設定（すべてexportで環境変数化）---

# --- TODO: Setting ---
# 要約に使うLLM（LM Studio の OpenAI互換サーバー。他PCのモデルも LM Studio Link 経由で同じ URL から使える）
# 接続先・キー・モデル名は Git 管理外の ~/.config/applaud/llm.env に置く（launchd は端末の環境変数を引き継がないため）
[ -f "$HOME/.config/applaud/llm.env" ] && source "$HOME/.config/applaud/llm.env"
# 文字起こしは speech.cpp（https://github.com/nyosegawa/speech.cpp）。モデルは初回に自動ダウンロードされる
export SPEECH_BIN="$HOME/.local/bin/speech"
export ASR_MODEL="reazonspeech-v2"
export VAD_MODEL="silero-vad"
# 実行する Python（venv）
export PYTHON_BIN="/path/to/AppLaud/.venv/bin/python3"

# --- TODO: Setting ---
# 監視するボイスレコーダーのボリューム名
export RECORDER_NAME="RECORDER"

# --- TODO: Setting ---
# 音声ファイルが格納されているUSBデバイス内のサブディレクトリ名
export VOICE_FILES_SUBDIR="RECORD"

# --- TODO: Setting ---
# 音声ファイルを移動する先のローカルディレクトリ
export AUDIO_DEST_DIR="/path/to/audio"

# --- TODO: Setting ---
# Markdown要約ファイルを出力する先のローカルディレクトリ
export MARKDOWN_OUTPUT_DIR="/path/to/markdown_output"

# --- TODO: Setting ---
# 実行するPythonスクリプトのパス
export PYTHON_SCRIPT_PATH="./transcribe_summarize.py"

# --- TODO: Setting ---
# 要約時に使用するプロンプトファイルのパス
export SUMMARY_PROMPT_FILE_PATH="../prompt/summary_prompt.txt"

# --- TODO: Setting ---
# 処理済みファイルを記録するJSONLファイルのパス
export PROCESSED_LOG_FILE="../debug/processed_log.jsonl"

# --- TODO: Setting ---
# 処理対象の拡張子 (zsh配列形式で定義)
export TARGET_EXTENSIONS_ARRAY=(-iname '*.wav' -o -iname '*.mp3' -o -iname '*.m4a')

# --- ここまで設定 ---

# 設定値の確認 (デバッグ用)
echo "--- config.sh 設定値 (スクリプト基準での解決前) --- "
echo "RECORDER_NAME: ${RECORDER_NAME}"
echo "AUDIO_DEST_DIR: ${AUDIO_DEST_DIR}"
echo "MARKDOWN_OUTPUT_DIR: ${MARKDOWN_OUTPUT_DIR}"
echo "PYTHON_SCRIPT_PATH: ${PYTHON_SCRIPT_PATH}"
echo "SUMMARY_PROMPT_FILE_PATH: ${SUMMARY_PROMPT_FILE_PATH}"
echo "PROCESSED_LOG_FILE: ${PROCESSED_LOG_FILE}"
echo "TARGET_EXTENSIONS_ARRAY (各要素):"
for element in "${TARGET_EXTENSIONS_ARRAY[@]}"; do
  echo "  - '$element'"
done
echo "-------------------------"
