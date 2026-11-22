import argparse
import datetime
import json
import os
import pathlib
import tempfile
import shutil
import re  # For filename sanitization
import subprocess
import urllib.request

from pydub import AudioSegment

# Constants
# speech.cpp は長い録音をそのまま扱えるので、分割は1時間を超えるときだけ（分割すると重複部分の文が二重になる）
CHUNK_MAX_DURATION_MS = 60 * 60 * 1000  # 60 minutes in milliseconds
OVERLAP_MS = 1 * 60 * 1000  # 1 minute in milliseconds
MAX_FILENAME_LENGTH = 50  # Max length for the AI generated part of the filename
LLM_TIMEOUT_SEC = 1800  # 要約はローカル/他PCのモデルなので長めに待つ
SPEECH_BIN = os.getenv("SPEECH_BIN", str(pathlib.Path.home() / ".local/bin/speech"))
ASR_MODEL = os.getenv("ASR_MODEL", "reazonspeech-v2")
VAD_MODEL = os.getenv("VAD_MODEL", "silero-vad")
ASR_TIMEOUT_SEC = 3600


def chat(prompt: str) -> str:
    """OpenAI互換API（LM Studio など）に1回問い合わせて本文を返す。

    ストリーミングで受ける。途中に応答待ちの上限があるゲートウェイを挟むと
    一括応答では遅いモデルの長い要約が切断されることがあるため。
    ストリーミング非対応のサーバーが一括JSONで返した場合は、そちらも読む。
    """
    base_url = os.environ["LLM_BASE_URL"].rstrip("/")
    payload = {
        "model": os.environ["LLM_MODEL"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "stream": True,
    }
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("LLM_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )
    parts: list[str] = []
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SEC) as response:
        content_type = response.headers.get_content_type()
        if content_type == "application/json":
            # ストリーミング非対応のサーバーは一括JSONで返す
            event = json.loads(response.read().decode("utf-8"))
            if "error" in event:
                raise ValueError(f"LLM error: {event['error']}")
            for choice in event.get("choices", []):
                parts.append(choice.get("message", {}).get("content") or "")
            content = "".join(parts)
            if not content.strip():
                raise ValueError("LLM returned an empty response.")
            return content.strip()
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[len("data:"):].strip()
            if data == "[DONE]":
                break
            event = json.loads(data)
            if "error" in event:
                raise ValueError(f"LLM stream error: {event['error']}")
            for choice in event.get("choices", []):
                parts.append(choice.get("delta", {}).get("content") or "")
    content = "".join(parts)
    if not content.strip():
        raise ValueError("LLM returned an empty response.")
    return content.strip()


def speech_transcribe(audio_path) -> str:
    """speech.cpp で音声をローカル文字起こしする。

    silero-vad が発話のある区間だけを認識に回すので、無音は空文字になる
    （Whisper のような「ご視聴ありがとうございました」の幻覚が出ない）。
    speech は WAV しか読めないため、他の形式は一時 WAV に変換して渡す。
    """
    audio_path = pathlib.Path(audio_path)
    with tempfile.TemporaryDirectory() as tmp_dir:
        wav_path = audio_path
        if audio_path.suffix.lower() != ".wav":
            wav_path = pathlib.Path(tmp_dir) / f"{audio_path.stem}.wav"
            AudioSegment.from_file(audio_path).export(wav_path, format="wav")
        result = subprocess.run(
            [SPEECH_BIN, "asr", ASR_MODEL, "--vad", VAD_MODEL, str(wav_path)],
            capture_output=True,
            text=True,
            timeout=ASR_TIMEOUT_SEC,
        )
    # 3 は「モデルの最大長で止まったが全文は出力済み」なので失敗にしない
    if result.returncode not in (0, 3):
        raise RuntimeError(
            f"speech asr failed (exit {result.returncode}): {result.stderr.strip()[-500:]}"
        )
    return result.stdout.strip()


def generate_filename_from_summary(summary_text):
    """Generates a filename suggestion from the summary text using the LLM."""
    print("Generating filename from summary...")
    prompt = (
        f"以下の要約内容の最も重要なトピックを反映した、具体的で短い日本語のファイル名を**一つだけ作成**してください。"
        f"ファイル名は、{MAX_FILENAME_LENGTH}文字以内の**一つの連続した文字列**とし、日本語、英数字、アンダースコア、ハイフンのみを使用してください。"
        f"拡張子は含めないでください。\n\n"
        f"例: AI戦略会議議事録\n\n"
        f"要約内容:\n{summary_text[:1000]}"
        f"\n\n作成ファイル名:"
    )
    try:
        # モデルが複数行で返すことがあるので先頭の非空行だけ使う
        suggested_name = chat(prompt).splitlines()[0].strip()
        print(f"API suggested filename: {suggested_name}")
        return suggested_name
    except Exception as e:
        print(f"Error during filename generation: {e}")
        return None


def sanitize_filename(filename_suggestion, max_length=MAX_FILENAME_LENGTH):
    """日本語（全角文字）も許容しつつ、ファイル名として不適切な記号のみ除去する。"""
    if not filename_suggestion:
        return "untitled_summary"

    # 先頭・末尾の空白除去
    text = filename_suggestion.strip()
    # 許可する文字: 日本語（全角）、英数字、アンダースコア、ハイフン
    # 除去する: \\/:*?"<>| などファイル名に使えない記号
    text = re.sub(r'[\\/:*?"<>|]', "", text)
    # 空白はアンダースコアに
    text = re.sub(r"[\s]+", "_", text)
    # 連続アンダースコア・ハイフンを1つに
    text = re.sub(r"[_\-]{2,}", "_", text)
    # 先頭・末尾のアンダースコア・ハイフン除去
    text = text.strip("_- ")
    # 長さ制限
    text = text[:max_length]
    if not text:
        return "untitled_summary"
    return text


def transcribe_chunk(audio_chunk_path, transcription_output_path):
    """Transcribes a single audio chunk locally and saves the transcription."""
    print(f"Transcribing chunk {audio_chunk_path}...")
    transcription_text = speech_transcribe(audio_chunk_path)
    if not transcription_text:
        print(f"Warning: Transcription for chunk {audio_chunk_path} returned no text.")

    # Save transcription to file
    try:
        with open(transcription_output_path, "w", encoding="utf-8") as f:
            f.write(transcription_text)
        print(f"Transcription for chunk saved to: {transcription_output_path}")
    except IOError as e:
        print(
            f"Error saving transcription for chunk {audio_chunk_path} to {transcription_output_path}: {e}"
        )
        # Decide if this error should be propagated or handled
        # For now, we'll return the text, but it won't be persisted for next run if saving failed.

    return transcription_text


def transcribe_audio(audio_file_path, temp_chunk_dir_path):
    """
    Handles audio transcription, including splitting long files into chunks
    with overlap, transcribing each chunk, and managing temporary files for reuse.
    Returns the full transcription text and a list of temporary chunk audio files created.
    """
    print(f"Loading audio file: {audio_file_path}...")
    try:
        audio = AudioSegment.from_file(audio_file_path)
    except Exception as e:
        raise ValueError(
            f"Could not read audio file {audio_file_path}. Ensure ffmpeg is installed if using non-wav/mp3. Error: {e}"
        )

    duration_ms = len(audio)
    print(f"Audio duration: {duration_ms / 1000 / 60:.2f} minutes")

    # --- 短い音声用キャッシュファイルパス ---
    short_transcription_cache = None
    if temp_chunk_dir_path is not None:
        short_transcription_cache = temp_chunk_dir_path / "full_transcription.txt"
    else:
        # fallback: use audio file dir
        short_transcription_cache = pathlib.Path(audio_file_path).parent / (
            pathlib.Path(audio_file_path).stem + "_transcription.txt"
        )

    if duration_ms <= CHUNK_MAX_DURATION_MS:
        # キャッシュがあれば再利用
        if short_transcription_cache.exists():
            print(f"Found cached transcription: {short_transcription_cache}")
            with open(short_transcription_cache, "r", encoding="utf-8") as f:
                return f.read()
        print("Audio is short enough, transcribing directly.")
        transcription = speech_transcribe(audio_file_path)
        # キャッシュとして保存
        try:
            with open(short_transcription_cache, "w", encoding="utf-8") as f:
                f.write(transcription)
            print(f"Transcription cached to: {short_transcription_cache}")
        except Exception as e:
            print(f"Warning: Failed to cache transcription: {e}")
        return transcription
    else:
        print(
            f"Audio is long, splitting into chunks with overlap into {temp_chunk_dir_path}..."
        )
        temp_chunk_dir_path.mkdir(parents=True, exist_ok=True)  # Ensure temp dir exists

        chunk_audio_files = []
        chunk_transcription_files = []
        all_transcriptions = []

        start_ms = 0
        chunk_id = 0
        while start_ms < duration_ms:
            end_ms = min(start_ms + CHUNK_MAX_DURATION_MS, duration_ms)
            chunk_id += 1

            chunk_audio_file_path = temp_chunk_dir_path / f"chunk_{chunk_id}.wav"
            chunk_transcription_file_path = (
                temp_chunk_dir_path / f"chunk_{chunk_id}_transcription.txt"
            )
            chunk_audio_files.append(chunk_audio_file_path)
            chunk_transcription_files.append(chunk_transcription_file_path)

            # Export audio chunk if it doesn't exist
            if not chunk_audio_file_path.exists():
                print(
                    f"Exporting audio chunk {chunk_id}: {start_ms}ms to {end_ms}ms to {chunk_audio_file_path}"
                )
                current_chunk_segment = audio[start_ms:end_ms]
                current_chunk_segment.export(chunk_audio_file_path, format="wav")
            else:
                print(f"Audio chunk {chunk_audio_file_path} already exists.")

            # Check for existing transcription or transcribe
            if chunk_transcription_file_path.exists():
                print(
                    f"Found existing transcription for chunk {chunk_id}: {chunk_transcription_file_path}"
                )
                try:
                    with open(
                        chunk_transcription_file_path, "r", encoding="utf-8"
                    ) as f:
                        transcription_part = f.read()
                except IOError as e:
                    print(
                        f"Error reading existing transcription {chunk_transcription_file_path}: {e}. Retranscribing."
                    )
                    # Fall through to transcribe if reading fails
                    transcription_part = transcribe_chunk(
                        chunk_audio_file_path, chunk_transcription_file_path
                    )
            else:
                print(f"Transcribing chunk {chunk_id}: {chunk_audio_file_path}")
                transcription_part = transcribe_chunk(
                    chunk_audio_file_path, chunk_transcription_file_path
                )

            all_transcriptions.append(transcription_part)

            if end_ms == duration_ms:
                break
            start_ms = max(0, end_ms - OVERLAP_MS)
            if start_ms >= duration_ms:
                break

        print(f"Processed {len(all_transcriptions)} chunks.")
        full_transcription = "\n\n".join(filter(None, all_transcriptions))
        return full_transcription  # Temporary chunk files are cleaned up by main


def summarize_text(text, prompt_template):
    """Summarizes the given text using the provided prompt template."""
    print("Summarizing text...")
    prompt = prompt_template.replace("{{TRANSCRIPTION}}", text)
    return chat(prompt)


def save_markdown(text, output_dir, generated_filename_base, file_date):
    """日本語タイトルも許容し、YYYYMMDD_タイトル.md 形式でMarkdownを保存する。既存ファイルがあれば連番を付与。"""
    # 日付+タイトルのファイル名例: 20240601_幾何学講義.md
    date_prefix = file_date.strftime("%Y%m%d")
    base_name = f"{date_prefix}_{generated_filename_base}"
    markdown_filename = f"{base_name}.md"
    output_path = pathlib.Path(output_dir) / markdown_filename
    count = 1
    # 既存ファイルがあれば連番を付与
    while output_path.exists():
        markdown_filename = f"{base_name}_{count}.md"
        output_path = pathlib.Path(output_dir) / markdown_filename
        count += 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"Markdown saved to: {output_path}")
    return markdown_filename  # 実際に使われたファイル名を返す


def log_processed_file(
    log_file_path, source_audio, output_markdown, status, error_message=None
):
    """Logs the processing information to a JSONL file."""
    log_entry = {
        "source_audio": source_audio,
        "output_markdown": output_markdown,
        "processed_at": datetime.datetime.now().isoformat(),
        "status": status,
    }
    if error_message:
        log_entry["error_message"] = error_message

    with open(log_file_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
    print(f"Logged to: {log_file_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe and summarize audio files in a directory."
    )
    parser.add_argument(
        "--audio_processing_dir",
        required=True,
        help="Directory containing audio files to process.",
    )
    parser.add_argument(
        "--markdown_output_dir",
        required=True,
        help="Directory to save the Markdown summary.",
    )
    parser.add_argument(
        "--summary_prompt_file_path",
        required=True,
        help="Path to the summary prompt template file.",
    )
    parser.add_argument(
        "--processed_log_file_path", required=True, help="Path to the JSONL log file."
    )
    args = parser.parse_args()

    missing_env = [k for k in ("LLM_BASE_URL", "LLM_MODEL") if not os.getenv(k)]
    if missing_env:
        message = f"{', '.join(missing_env)} environment variable not set."
        print(f"Error: {message}")
        log_processed_file(
            args.processed_log_file_path,
            pathlib.Path(args.audio_processing_dir).name,
            None,
            "failure",
            message,
        )
        return

    processing_dir = pathlib.Path(args.audio_processing_dir)
    markdown_output_dir = pathlib.Path(args.markdown_output_dir)
    summary_prompt_file_path = pathlib.Path(args.summary_prompt_file_path)
    processed_log_file_path = pathlib.Path(args.processed_log_file_path)

    done_dir = processing_dir / "done"
    done_dir.mkdir(parents=True, exist_ok=True)

    # Process each audio file in the directory
    audio_extensions = [".wav", ".mp3", ".m4a"]
    audio_files_to_process = [
        f
        for f in processing_dir.iterdir()
        if f.is_file() and f.suffix.lower() in audio_extensions
    ]

    if not audio_files_to_process:
        print(
            f"No audio files found in {processing_dir} with extensions {audio_extensions}"
        )
        return

    print(
        f"Found {len(audio_files_to_process)} audio files to process in {processing_dir}"
    )

    for audio_file_path in audio_files_to_process:
        original_audio_path = audio_file_path
        original_audio_filename = original_audio_path.name
        original_audio_filename_stem = original_audio_path.stem
        output_markdown_filename = None
        print(f"\n--- Processing file: {original_audio_filename} ---")

        # Define a specific temporary directory for this audio file's chunks
        temp_base_dir = pathlib.Path(".").resolve() / ".tmp_chunks"
        # Ensure unique temp dir name, even if filenames are similar across different original dirs
        # (though in this script, all files come from the same processing_dir)
        temp_chunk_processing_dir = (
            temp_base_dir / f"{original_audio_filename_stem}_chunks"
        )

        cleanup_temp_dir_on_success = False  # Flag to control cleanup

        try:
            # Check duration to decide if temp_chunk_processing_dir is needed
            audio_for_duration_check = AudioSegment.from_file(original_audio_path)
            if len(audio_for_duration_check) > CHUNK_MAX_DURATION_MS:
                temp_chunk_processing_dir.mkdir(parents=True, exist_ok=True)
                cleanup_temp_dir_on_success = (
                    True  # Mark for cleanup only if it was used
                )
                print(
                    f"Using temporary directory for chunks: {temp_chunk_processing_dir}"
                )

            with open(summary_prompt_file_path, "r", encoding="utf-8") as f:
                prompt_template = f.read()

            transcription = None
            try:
                transcription = transcribe_audio(
                    original_audio_path,
                    temp_chunk_processing_dir if cleanup_temp_dir_on_success else None,
                )
            except Exception as e:
                print(f"Error during transcription for {original_audio_filename}: {e}")
                log_processed_file(
                    processed_log_file_path,
                    original_audio_filename,
                    None,
                    "transcribe_failure",
                    str(e),
                )
                # Continue to the next file if transcription fails
                continue

            if not transcription.strip():
                # 無音の録音は要約できない。毎回再処理しないよう done へ移す
                print(f"No speech detected in {original_audio_filename}.")
                log_processed_file(
                    processed_log_file_path,
                    original_audio_filename,
                    None,
                    "no_speech",
                )
                shutil.move(
                    str(original_audio_path), str(done_dir / original_audio_filename)
                )
                continue

            try:
                summary = summarize_text(transcription, prompt_template)
                suggested_filename_base = generate_filename_from_summary(summary)
                sanitized_filename_base = sanitize_filename(suggested_filename_base)

                # Get audio file creation date
                file_creation_timestamp = original_audio_path.stat().st_ctime
                file_creation_date = datetime.datetime.fromtimestamp(
                    file_creation_timestamp
                )

                output_markdown_filename = save_markdown(
                    summary,
                    markdown_output_dir,
                    sanitized_filename_base,
                    file_creation_date,
                )
                log_processed_file(
                    processed_log_file_path,
                    original_audio_filename,
                    output_markdown_filename,
                    "summary_success",
                )
                print(f"Processing successful for {original_audio_filename}.")

                # Move processed file to done directory
                try:
                    shutil.move(
                        str(original_audio_path),
                        str(done_dir / original_audio_filename),
                    )
                    print(f"Moved {original_audio_filename} to {done_dir}")
                except Exception as e:
                    print(f"Error moving {original_audio_filename} to {done_dir}: {e}")
                    # Log this failure separately if needed, or add to existing log
                    log_processed_file(
                        processed_log_file_path,
                        original_audio_filename,
                        output_markdown_filename,  # Markdown might have been created
                        "move_to_done_failure",
                        f"Failed to move to {done_dir}: {str(e)}",
                    )

                # Clean up temp chunk dir if it was used and successful
                if cleanup_temp_dir_on_success and temp_chunk_processing_dir.exists():
                    try:
                        shutil.rmtree(temp_chunk_processing_dir)
                        print(
                            f"Successfully removed temporary chunk directory: {temp_chunk_processing_dir}"
                        )
                    except Exception as e:
                        print(
                            f"Warning: Failed to remove temporary chunk directory {temp_chunk_processing_dir}: {e}"
                        )

            except Exception as e:
                error_msg = f"Error summarizing {original_audio_filename}: {e}"
                print(error_msg)
                log_processed_file(
                    processed_log_file_path,
                    original_audio_filename,
                    output_markdown_filename,  # Markdown might have been created or not
                    "summary_failure",
                    str(e),
                )
                print(
                    f"Temporary chunk files (if any) for {original_audio_filename} will be kept for next run due to error."
                )
                # Continue to the next file
                continue

        except Exception as e:
            error_msg = f"Unhandled error processing {original_audio_filename}: {e}"
            print(error_msg)
            log_processed_file(
                processed_log_file_path,
                original_audio_filename,
                output_markdown_filename,  # Markdown might have been created or not
                "failure",
                str(e),
            )
            print(
                f"Temporary chunk files (if any) for {original_audio_filename} will be kept for next run due to error."
            )
            # Continue to the next file
            continue

    print("\nAll files processed.")


if __name__ == "__main__":
    main()
