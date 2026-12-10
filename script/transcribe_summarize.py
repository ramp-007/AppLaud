import argparse
import datetime
import hashlib
import json
import math
import os
import pathlib
import tempfile
import shutil
import re
import subprocess
import time
import urllib.error
import urllib.request
import wave

# Constants
# speech.cpp は長い録音をそのまま扱えるので、分割は1時間を超えるときだけ（分割すると重複部分の文が二重になる）
CHUNK_MAX_DURATION_MS = 60 * 60 * 1000  # 60 minutes in milliseconds
OVERLAP_MS = 1 * 60 * 1000  # 1 minute in milliseconds
QUIET_CHAR_LIMIT = 60  # これより短い文字起こしは「ほぼ無音」として LLM に渡さない
DIGEST_CHARS_PER_LINE = 200  # 話の量に合わせ、この文字数ごとに1行まで書かせる
DIGEST_MAX_LINES = 10
DAY_NOTE_TITLE = "1日の記録"
DAY_PROMPT_FILENAME = "day_summary_prompt.txt"
RECORDING_STEM = re.compile(r"^(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})$")
WEEKDAYS = "月火水木金土日"
DIGEST_FAILED = "- （まとめを作れませんでした。次の実行で作り直します）"
LLM_TIMEOUT_SEC = 1800  # 要約はローカル/他PCのモデルなので長めに待つ
LLM_RETRY_WAITS_SEC = (30, 90)  # 接続先が混んでいる（503 など）ときに待ってやり直す間隔
LLM_BUSY_CODES = (429, 502, 503)
PROGRESS_FILENAME = "progress.json"
# 考える段階を省かせる。Swift は既定だと1本ごとに約4000トークン考え、1本に6〜12分かかっていた
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "none")
SPEECH_BIN = os.getenv("SPEECH_BIN", str(pathlib.Path.home() / ".local/bin/speech"))
ASR_MODEL = os.getenv("ASR_MODEL", "cohere-transcribe-2.0")
ASR_LANGUAGE = os.getenv("ASR_LANGUAGE", "ja")
VAD_MODEL = os.getenv("VAD_MODEL", "silero-vad")
ASR_TIMEOUT_SEC = 3600


def load_api_key() -> str:
    """APIキーを環境変数またはmacOSキーチェーンから取得する。"""
    environment_key = os.getenv("LLM_API_KEY")
    if environment_key:
        return environment_key

    security_bin = os.getenv("SECURITY_BIN", "/usr/bin/security")
    result = subprocess.run(
        [
            security_bin,
            "find-generic-password",
            "-w",
            "-s",
            "local.applaud.llm",
            "-a",
            "default",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("APIキーがキーチェーンに登録されていません。")
    api_key = result.stdout.strip()
    if not api_key:
        raise RuntimeError("APIキーがキーチェーンに登録されていません。")
    return api_key


def chat(prompt: str) -> str:
    """接続先が混んでいて断られたら、少し待ってやり直す。"""
    for wait in LLM_RETRY_WAITS_SEC:
        try:
            return chat_once(prompt)
        except urllib.error.HTTPError as e:
            if e.code not in LLM_BUSY_CODES:
                raise
            print(f"LLM busy (HTTP {e.code}); retrying in {wait}s")
            time.sleep(wait)
    return chat_once(prompt)


def chat_once(prompt: str) -> str:
    """OpenAI互換API（LM Studio など）に1回問い合わせて本文を返す。

    ストリーミングで受ける。ゲートウェイ（Bifrost の vram-gate）は応答が60秒返らないと
    切るため、一括応答だと遅いモデルの長い要約が 503 になる。
    """
    base_url = os.environ["LLM_BASE_URL"].rstrip("/")
    payload = {
        "model": os.environ["LLM_MODEL"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "stream": True,
    }
    if LLM_REASONING_EFFORT:
        payload["reasoning_effort"] = LLM_REASONING_EFFORT
    headers = {"Content-Type": "application/json"}
    api_key = load_api_key()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
    )
    parts: list[str] = []
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SEC) as response:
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


FFMPEG_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")  # launchd の PATH には Homebrew が入らない


def find_tool(name: str) -> str:
    found = shutil.which(name) or next(
        (str(pathlib.Path(d) / name) for d in FFMPEG_DIRS if (pathlib.Path(d) / name).exists()), None
    )
    if not found:
        raise RuntimeError(f"{name} が見つかりません。MP3・M4A を扱うには ffmpeg を入れてください（brew install ffmpeg）。")
    return found


def audio_duration_ms(path) -> int:
    """音声の長さ（ミリ秒）。PCM の WAV は標準ライブラリで、それ以外は ffprobe で測る。"""
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() * 1000 // w.getframerate()
    except (wave.Error, EOFError):
        pass
    result = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError(f"Could not read audio file {path}: {result.stderr.strip()[-300:]}")
    return int(float(result.stdout.strip()) * 1000)


def export_wav(src, dst, start_ms: int = 0, end_ms=None) -> None:
    """src の start_ms〜end_ms を WAV で書く。PCM の WAV は標準ライブラリで、それ以外は ffmpeg で変換する。"""
    try:
        with wave.open(str(src), "rb") as r:
            rate = r.getframerate()
            r.setpos(min(r.getnframes(), start_ms * rate // 1000))
            last = r.getnframes() if end_ms is None else min(r.getnframes(), end_ms * rate // 1000)
            params = r.getparams()
            frames = r.readframes(max(0, last - r.tell()))
    except (wave.Error, EOFError):
        cmd = [find_tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-ss", f"{start_ms / 1000}", "-i", str(src)]
        if end_ms is not None:
            cmd += ["-t", f"{(end_ms - start_ms) / 1000}"]
        result = subprocess.run(cmd + ["-f", "wav", str(dst)], capture_output=True, text=True)
        if result.returncode != 0:
            raise ValueError(f"Could not convert audio file {src}: {result.stderr.strip()[-300:]}")
        return
    with wave.open(str(dst), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)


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
            export_wav(audio_path, wav_path)
        result = subprocess.run(
            [SPEECH_BIN, "asr", ASR_MODEL, "--language", ASR_LANGUAGE, "--vad", VAD_MODEL, str(wav_path)],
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
    duration_ms = audio_duration_ms(audio_file_path)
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
                export_wav(audio_file_path, chunk_audio_file_path, start_ms, end_ms)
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


def recording_start(stem: str, fallback_path: pathlib.Path) -> datetime.datetime:
    """録音の開始時刻。録音機の名前（YYYY-MM-DD-HH-MM-SS）から取り、読めなければファイルの時刻を使う。"""
    if RECORDING_STEM.match(stem):
        return datetime.datetime.strptime(stem, "%Y-%m-%d-%H-%M-%S")
    return datetime.datetime.fromtimestamp(fallback_path.stat().st_mtime)


def transcription_path(processing_dir: pathlib.Path, stem: str) -> pathlib.Path:
    return processing_dir / f"{stem}_transcription.txt"


def is_quiet(text: str) -> bool:
    return len("".join(text.split())) < QUIET_CHAR_LIMIT


def prompt_key(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def read_cache(path: pathlib.Path, key: str):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("text") if data.get("key") == key else None


def write_cache(path: pathlib.Path, key: str, text: str) -> None:
    path.write_text(json.dumps({"key": key, "text": text}, ensure_ascii=False), encoding="utf-8")


def as_bullets(text: str, max_lines: int) -> str:
    """小さいモデルの返事を「- 」で始まる短い行にそろえる（見出しや前置きを落とす）。"""
    lines = []
    for raw in text.splitlines():
        line = raw.strip().lstrip("#*・-•　 ").strip()
        if not line or raw.strip().startswith("#"):
            continue
        lines.append(f"- {line}")
    return "\n".join(lines[:max_lines])


def digest_lines(text: str) -> int:
    """短い録音を水増しさせず、長い録音の後半を落とさせないよう、行数を長さで決める。"""
    chars = len("".join(text.split()))
    return max(1, min(DIGEST_MAX_LINES, math.ceil(chars / DIGEST_CHARS_PER_LINE)))


def recording_digest(processing_dir: pathlib.Path, stem: str, text: str, prompt_template: str) -> str:
    """録音1本の短いまとめ。指示文と文字起こしが同じならキャッシュを返す。"""
    cache = processing_dir / f"{stem}_digest.json"
    lines = digest_lines(text)
    key = prompt_key(prompt_template, text, str(lines))
    cached = read_cache(cache, key)
    if cached is not None:
        return cached
    prompt = prompt_template.replace("{{LINES}}", str(lines)).replace("{{TRANSCRIPTION}}", text)
    digest = as_bullets(chat(prompt), lines)
    if not digest:
        raise ValueError("LLM returned no usable lines.")
    write_cache(cache, key, digest)
    return digest


def day_summary(processing_dir: pathlib.Path, day: datetime.date, timeline: str, prompt_template: str):
    cache = processing_dir / f"{day.isoformat()}_day_summary.json"
    key = prompt_key(prompt_template, timeline)
    cached = read_cache(cache, key)
    if cached is not None:
        return cached
    try:
        summary = as_bullets(chat(prompt_template.replace("{{DIGESTS}}", timeline)), 3)
    except Exception as e:
        print(f"Warning: day summary failed for {day}: {e}")
        return None
    if summary:
        write_cache(cache, key, summary)
    return summary or None


def day_recordings(processing_dir: pathlib.Path, day: datetime.date):
    """その日の文字起こしを時刻順に (開始時刻, 名前, 本文) で返す。"""
    recordings = []
    for path in processing_dir.glob("*_transcription.txt"):
        stem = path.name[: -len("_transcription.txt")]
        start = recording_start(stem, path)
        if start.date() == day:
            recordings.append((start, stem, path.read_text(encoding="utf-8")))
    return sorted(recordings)


def build_day_note(processing_dir, markdown_output_dir, day, digest_prompt, day_prompt, failed_stems=frozenset()) -> str:
    """その日の文字起こしすべてから日次メモを作り直し、同じ名前に上書きする。ファイル名を返す。"""
    processing_dir = pathlib.Path(processing_dir)
    sections = []
    quiet_since = None
    for start, stem, text in day_recordings(processing_dir, day):
        if is_quiet(text):
            quiet_since = quiet_since or start
            continue
        if quiet_since:
            sections.append((quiet_since, f"{quiet_since:%H:%M}〜{start:%H:%M} ほぼ無音", "", False))
            quiet_since = None
        try:
            if stem in failed_stems:
                raise RuntimeError("already failed in this run")
            digest = recording_digest(processing_dir, stem, text, digest_prompt)
        except Exception as e:
            print(f"Warning: digest failed for {stem}: {e}")
            sections.append((start, f"{start:%H:%M}", DIGEST_FAILED, False))
            continue
        sections.append((start, f"{start:%H:%M}", digest, True))
    if quiet_since:
        sections.append((quiet_since, f"{quiet_since:%H:%M}〜 ほぼ無音", "", False))

    timeline = "\n\n".join(f"### {heading}\n{body}".rstrip() for _, heading, body, _ in sections)
    usable = [f"{heading}\n{body}" for _, heading, body, ok in sections if ok]
    summary = day_summary(processing_dir, day, "\n".join(usable), day_prompt) if len(usable) >= 2 else None

    parts = [f"# {day:%Y年%m月%d日}（{WEEKDAYS[day.weekday()]}）の記録"]
    if summary:
        parts.append(f"## この日のまとめ\n{summary}")
    parts.append(f"## 時間の流れ\n{timeline}" if timeline else "## 時間の流れ\n録音はありません。")
    note = "\n\n".join(parts) + "\n"

    output_dir = pathlib.Path(markdown_output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{day:%Y%m%d}_{DAY_NOTE_TITLE}.md"
    tmp_path = output_dir / f".{filename}.tmp"
    tmp_path.write_text(note, encoding="utf-8")
    os.replace(tmp_path, output_dir / filename)
    print(f"Day note saved to: {output_dir / filename}")
    return filename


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


def move_to_done(audio_path: pathlib.Path, done_dir: pathlib.Path, log_path, note_name) -> None:
    try:
        shutil.move(str(audio_path), str(done_dir / audio_path.name))
        print(f"Moved {audio_path.name} to {done_dir}")
    except Exception as e:
        print(f"Error moving {audio_path.name} to {done_dir}: {e}")
        log_processed_file(log_path, audio_path.name, note_name, "move_to_done_failure", f"Failed to move to {done_dir}: {e}")


def transcribe_recording(audio_path: pathlib.Path, processing_dir: pathlib.Path) -> str:
    """文字起こしをして、日次メモの作り直しに使えるよう音声フォルダに必ず残す。"""
    cache = transcription_path(processing_dir, audio_path.stem)
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    temp_chunk_dir = pathlib.Path(".").resolve() / ".tmp_chunks" / f"{audio_path.stem}_chunks"
    is_long = audio_duration_ms(audio_path) > CHUNK_MAX_DURATION_MS
    if is_long:
        temp_chunk_dir.mkdir(parents=True, exist_ok=True)
    text = transcribe_audio(audio_path, temp_chunk_dir if is_long else None)
    cache.write_text(text, encoding="utf-8")
    if is_long:
        shutil.rmtree(temp_chunk_dir, ignore_errors=True)
    return text


class Progress:
    """取り込みの進み具合を、処理記録の隣の progress.json に書く（設定画面が読む）。"""

    def __init__(self, log_path, total: int):
        self.path = pathlib.Path(log_path).with_name(PROGRESS_FILENAME)
        self.total = total
        self.done = 0
        self.started = time.time()

    def step(self, current: str, stage: str) -> None:
        self.write("running", current, stage)

    def finish(self) -> None:
        self.write("finished", None, None)

    def remaining_minutes(self):
        if not self.done:
            return None
        per_file = (time.time() - self.started) / self.done
        return round(per_file * (self.total - self.done) / 60)

    def write(self, state: str, current, stage) -> None:
        data = {
            "state": state,
            "total": self.total,
            "done": self.done,
            "current": current,
            "stage": stage,
            "remaining_minutes": self.remaining_minutes() if state == "running" else 0,
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        if state == "running" and self.done < self.total:
            eta = data["remaining_minutes"]
            print(f"進み具合: {self.done + 1}/{self.total} 本目（{stage}）" + (f" 残り約{eta}分" if eta is not None else ""))
        elif state == "running":
            print(f"進み具合: {self.total}本を処理し、{stage}を作っています")
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"Warning: progress not written: {e}")


def process_directory(processing_dir, markdown_output_dir, digest_prompt, day_prompt, log_path) -> None:
    processing_dir = pathlib.Path(processing_dir)
    done_dir = processing_dir / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    audio_files = sorted(
        f for f in processing_dir.iterdir() if f.is_file() and f.suffix.lower() in (".wav", ".mp3", ".m4a")
    )
    if not audio_files:
        print(f"No audio files found in {processing_dir}")
        return

    ready: dict[datetime.date, list[pathlib.Path]] = {}
    failed_stems: set[str] = set()
    progress = Progress(log_path, len(audio_files))
    for index, audio_path in enumerate(audio_files):
        progress.done = index
        print(f"\n--- Processing file: {audio_path.name} ---")
        progress.step(audio_path.stem, "文字起こし")
        try:
            text = transcribe_recording(audio_path, processing_dir)
        except Exception as e:
            print(f"Error during transcription for {audio_path.name}: {e}")
            log_processed_file(log_path, audio_path.name, None, "transcribe_failure", str(e))
            continue
        day = recording_start(audio_path.stem, audio_path).date()
        if not text.strip():
            print(f"No speech detected in {audio_path.name}.")
            log_processed_file(log_path, audio_path.name, None, "no_speech")
            move_to_done(audio_path, done_dir, log_path, None)
            ready.setdefault(day, [])
            continue
        if not is_quiet(text):
            progress.step(audio_path.stem, "要約")
            try:
                recording_digest(processing_dir, audio_path.stem, text, digest_prompt)
            except Exception as e:
                print(f"Error summarizing {audio_path.name}: {e}")
                log_processed_file(log_path, audio_path.name, None, "summary_failure", str(e))
                failed_stems.add(audio_path.stem)
                ready.setdefault(day, [])
                continue
        ready.setdefault(day, []).append(audio_path)
    progress.done = len(audio_files)
    progress.step("1日の記録", "日次メモ")

    for day, paths in sorted(ready.items()):
        try:
            note_name = build_day_note(
                processing_dir, markdown_output_dir, day, digest_prompt, day_prompt, failed_stems
            )
        except Exception as e:
            print(f"Error writing day note for {day}: {e}")
            for audio_path in paths:
                log_processed_file(log_path, audio_path.name, None, "summary_failure", str(e))
            continue
        for audio_path in paths:
            log_processed_file(log_path, audio_path.name, note_name, "summary_success")
            move_to_done(audio_path, done_dir, log_path, note_name)

    progress.finish()
    print("\nAll files processed.")


def main():
    parser = argparse.ArgumentParser(description="録音を文字起こしし、1日1枚の記録メモにまとめる。")
    parser.add_argument("--audio_processing_dir", required=True)
    parser.add_argument("--markdown_output_dir", required=True)
    parser.add_argument(
        "--summary_prompt_file_path",
        required=True,
        help=f"録音1本を短くまとめる指示文。1日のまとめの指示文は同じフォルダの {DAY_PROMPT_FILENAME}。",
    )
    parser.add_argument("--processed_log_file_path", required=True)
    parser.add_argument(
        "--rebuild_date",
        help="YYYY-MM-DD。音声を処理せず、その日の文字起こしから記録メモだけを作り直す。",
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

    digest_prompt_path = pathlib.Path(args.summary_prompt_file_path)
    digest_prompt = digest_prompt_path.read_text(encoding="utf-8")
    day_prompt = (digest_prompt_path.parent / DAY_PROMPT_FILENAME).read_text(encoding="utf-8")

    if args.rebuild_date:
        day = datetime.date.fromisoformat(args.rebuild_date)
        build_day_note(args.audio_processing_dir, args.markdown_output_dir, day, digest_prompt, day_prompt)
        return

    process_directory(
        args.audio_processing_dir,
        args.markdown_output_dir,
        digest_prompt,
        day_prompt,
        args.processed_log_file_path,
    )


if __name__ == "__main__":
    main()
