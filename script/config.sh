#!/bin/zsh

# --- 設定（すべてexportで環境変数化）---

# 要約に使うLLM。接続先とモデルは設定GUIが書く settings.plist から読み込む
export LLM_BASE_URL=""
export LLM_MODEL=""
# 文字起こしは speech.cpp。モデルは初回に自動ダウンロードされる
export SPEECH_BIN="$HOME/.local/bin/speech"
export ASR_MODEL="cohere-transcribe-2.0"
export ASR_LANGUAGE="ja"
export VAD_MODEL="silero-vad"
# 実行する Python（venv）
export PYTHON_BIN="$HOME/Documents/project/AppLaud/.venv/bin/python3"

# --- TODO: Setting ---
# 監視するボイスレコーダーのボリューム名
export RECORDER_NAME="NO NAME"

# --- TODO: Setting ---
# 音声ファイルが格納されているUSBデバイス内のサブディレクトリ名
export VOICE_FILES_SUBDIR="RECORD"

# --- TODO: Setting ---
# 音声ファイルを移動する先のローカルディレクトリ
export AUDIO_DEST_DIR="$HOME/Documents/AppLaud-audio"

# --- TODO: Setting ---
# Markdown要約ファイルを出力する先のローカルディレクトリ
export MARKDOWN_OUTPUT_DIR="$HOME/Documents/AppLaud-notes"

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

# 設定GUIの値で上書きする。APIキーはここに置かず、Pythonがキーチェーンから読む
APPLAUD_SETTINGS_FILE="${APPLAUD_SETTINGS_FILE:-$HOME/.config/applaud/settings.plist}"
applaud_setting() {
  /usr/libexec/PlistBuddy -c "Print :$1" "$APPLAUD_SETTINGS_FILE" 2>/dev/null
}

if [[ -f "$APPLAUD_SETTINGS_FILE" ]]; then
  if value=$(applaud_setting recorderName); then export RECORDER_NAME="$value"; fi
  if value=$(applaud_setting voiceFilesSubdirectory); then export VOICE_FILES_SUBDIR="$value"; fi
  if value=$(applaud_setting audioDestination); then export AUDIO_DEST_DIR="$value"; fi
  if value=$(applaud_setting markdownDestination); then export MARKDOWN_OUTPUT_DIR="$value"; fi
  if value=$(applaud_setting apiBaseURL); then export LLM_BASE_URL="$value"; fi
  if value=$(applaud_setting apiModel); then export LLM_MODEL="$value"; fi
  if value=$(applaud_setting speechBinary); then export SPEECH_BIN="$value"; fi
  if value=$(applaud_setting asrModel); then export ASR_MODEL="$value"; fi
  if value=$(applaud_setting vadModel); then export VAD_MODEL="$value"; fi
  if value=$(applaud_setting pythonBinary); then export PYTHON_BIN="$value"; fi
fi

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

# 設定内容の確認用 (デバッグ時にコメントを外してください)
# echo "RECORDER_NAME: $RECORDER_NAME"
# echo "AUDIO_DEST_DIR: $AUDIO_DEST_DIR"
# echo "MARKDOWN_OUTPUT_DIR: $MARKDOWN_OUTPUT_DIR"
# echo "PYTHON_SCRIPT_PATH: $PYTHON_SCRIPT_PATH"
# echo "SEARCH_PATTERNS: ${SEARCH_PATTERNS[@]}"
# echo "STATUS_FILE_PATH: $STATUS_FILE_PATH"
# echo "PROMPT_TEMPLATE_PATH: $PROMPT_TEMPLATE_PATH" 