import json
import pathlib
import tempfile
import unittest
import urllib.error
from unittest import mock

import transcribe_summarize as app

TALK = "午前中は倉庫で部品の数を数えて、そのあと昼ごはんにカレーを食べに行った話をしました。" * 2


def write(path: pathlib.Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


class TempDirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.audio = root / "audio"
        self.out = root / "out"
        self.audio.mkdir()
        self.log = root / "log.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, day="2026-01-05", chat_reply="- 部品を数えた\n- 昼はカレー"):
        with mock.patch.object(app, "chat", return_value=chat_reply) as chat:
            name = app.build_day_note(
                self.audio, self.out, app.datetime.date.fromisoformat(day), "D {{TRANSCRIPTION}}", "S {{DIGESTS}}"
            )
        return name, (self.out / name).read_text(encoding="utf-8"), chat


class DayNoteTests(TempDirs):
    def test_recordings_are_listed_in_time_order_for_their_own_day(self):
        write(self.audio / "2026-01-05-13-00-00_transcription.txt", TALK)
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        write(self.audio / "2026-01-06-09-00-00_transcription.txt", TALK)
        name, note, _ = self.build()
        self.assertEqual(name, "20260105_1日の記録.md")
        self.assertLess(note.index("### 09:00"), note.index("### 13:00"))
        self.assertEqual(note.count("### "), 2)
        self.assertIn("## この日のまとめ", note)

    def test_quiet_recordings_become_one_line_without_llm(self):
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", "")
        write(self.audio / "2026-01-05-09-30-00_transcription.txt", "嘘です。")
        write(self.audio / "2026-01-05-10-00-00_transcription.txt", TALK)
        write(self.audio / "2026-01-05-11-00-00_transcription.txt", TALK + "午後")
        _, note, chat = self.build()
        self.assertIn("### 09:00〜10:00 ほぼ無音", note)
        self.assertNotIn("嘘です", note)
        prompts = [c.args[0] for c in chat.call_args_list]
        self.assertFalse(any("嘘です" in p for p in prompts))

    def test_digest_line_limit_grows_with_recording_length(self):
        reply = "\n".join(f"- 話題{i}" for i in range(1, 13))
        for chars, lines in ((100, 1), (1240, 3), (4250, 9), (9000, 10)):
            with self.subTest(chars=chars):
                text = "あ" * chars
                with mock.patch.object(app, "chat", return_value=reply) as chat:
                    digest = app.recording_digest(self.audio, f"stem{chars}", text, "{{LINES}}行 {{TRANSCRIPTION}}")
                self.assertEqual(digest.count("\n") + 1, lines)
                self.assertTrue(chat.call_args.args[0].startswith(f"{lines}行 "))

    def test_single_recording_day_has_no_day_summary(self):
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        _, note, chat = self.build()
        self.assertNotIn("## この日のまとめ", note)
        self.assertEqual(chat.call_count, 1)

    def test_rerun_overwrites_same_file_and_reuses_cache(self):
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        self.build()
        _, _, chat = self.build()
        self.assertEqual(chat.call_count, 0)
        self.assertEqual([p.name for p in self.out.iterdir()], ["20260105_1日の記録.md"])

    def test_meeting_frame_is_not_used(self):
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        _, note, _ = self.build(chat_reply="## 議事録\n- 部品を数えた")
        self.assertNotIn("議事録", note)
        self.assertIn("- 部品を数えた", note)

    def test_failed_digest_is_not_fed_into_day_summary(self):
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        write(self.audio / "2026-01-05-10-00-00_transcription.txt", TALK + "別の話")
        write(self.audio / "2026-01-05-11-00-00_transcription.txt", TALK + "午後")

        def chat(prompt):
            if prompt.startswith("D ") and "別の話" in prompt:
                raise RuntimeError("503")
            return "- まとめ"

        with mock.patch.object(app, "chat", side_effect=chat) as mocked:
            name = app.build_day_note(
                self.audio, self.out, app.datetime.date(2026, 1, 5), "D {{TRANSCRIPTION}}", "S {{DIGESTS}}"
            )
        day_prompt = [c.args[0] for c in mocked.call_args_list if c.args[0].startswith("S ")][0]
        self.assertNotIn("作れませんでした", day_prompt)
        self.assertIn(app.DIGEST_FAILED, (self.out / name).read_text(encoding="utf-8"))


class ProcessDirectoryTests(TempDirs):
    def run_dir(self, chat):
        with mock.patch.object(app, "chat", side_effect=chat), mock.patch.object(
            app, "transcribe_audio", side_effect=AssertionError("cached transcription expected")
        ), mock.patch.object(app, "audio_duration_ms", return_value=0):
            app.process_directory(self.audio, self.out, "D {{TRANSCRIPTION}}", "S {{DIGESTS}}", self.log)
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_failed_digest_keeps_audio_and_still_writes_note(self):
        for stem, text in (("2026-01-05-09-00-00", TALK), ("2026-01-05-10-00-00", "")):
            write(self.audio / f"{stem}.WAV", "")
            write(self.audio / f"{stem}_transcription.txt", text)

        def chat(prompt):
            if prompt.startswith("D "):
                raise RuntimeError("LLM down")
            return "- まとめ"

        log = self.run_dir(chat)
        self.assertTrue((self.audio / "2026-01-05-09-00-00.WAV").exists())
        self.assertTrue((self.audio / "done" / "2026-01-05-10-00-00.WAV").exists())
        self.assertEqual({e["status"] for e in log}, {"summary_failure", "no_speech"})
        self.assertTrue((self.out / "20260105_1日の記録.md").exists())

    def test_progress_file_counts_recordings_and_ends_finished(self):
        for stem in ("2026-01-05-09-00-00", "2026-01-05-10-00-00"):
            write(self.audio / f"{stem}.WAV", "")
            write(self.audio / f"{stem}_transcription.txt", TALK)
        seen = []
        real_write = app.Progress.write

        def spy(progress, state, current, stage):
            seen.append((state, progress.done, current, stage))
            real_write(progress, state, current, stage)

        with mock.patch.object(app.Progress, "write", spy):
            self.run_dir(lambda prompt: "- まとめ")
        self.assertEqual(seen[0], ("running", 0, "2026-01-05-09-00-00", "文字起こし"))
        self.assertIn(("running", 1, "2026-01-05-10-00-00", "要約"), seen)
        final = json.loads(self.log.with_name(app.PROGRESS_FILENAME).read_text(encoding="utf-8"))
        self.assertEqual((final["state"], final["done"], final["total"]), ("finished", 2, 2))

    def test_success_moves_audio_and_logs_day_note(self):
        write(self.audio / "2026-01-05-09-00-00.WAV", "")
        write(self.audio / "2026-01-05-09-00-00_transcription.txt", TALK)
        log = self.run_dir(lambda prompt: "- まとめ")
        self.assertTrue((self.audio / "done" / "2026-01-05-09-00-00.WAV").exists())
        self.assertEqual(log[-1]["status"], "summary_success")
        self.assertEqual(log[-1]["output_markdown"], "20260105_1日の記録.md")


class BusyRetryTests(unittest.TestCase):
    def busy(self, code=503):
        return urllib.error.HTTPError("http://llm.invalid", code, "busy", {}, None)

    def test_busy_server_is_retried_until_it_answers(self):
        with mock.patch.object(app, "chat_once", side_effect=[self.busy(), self.busy(), "- 返事"]) as once, \
                mock.patch.object(app.time, "sleep") as sleep:
            self.assertEqual(app.chat("p"), "- 返事")
        self.assertEqual(once.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_gives_up_after_retries(self):
        with mock.patch.object(app, "chat_once", side_effect=self.busy()), mock.patch.object(app.time, "sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                app.chat("p")

    def test_other_errors_are_not_retried(self):
        with mock.patch.object(app, "chat_once", side_effect=self.busy(401)) as once, \
                mock.patch.object(app.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                app.chat("p")
        self.assertEqual(once.call_count, 1)
        sleep.assert_not_called()


class RequestTests(unittest.TestCase):
    def test_request_asks_the_model_not_to_think(self):
        stream = mock.MagicMock()
        stream.__enter__.return_value = [b'data: {"choices": [{"delta": {"content": "- \\u8fd4\\u4e8b"}}]}\n', b"data: [DONE]\n"]
        env = {"LLM_BASE_URL": "https://llm.invalid/v1", "LLM_MODEL": "m", "LLM_API_KEY": "test"}
        with mock.patch.dict(app.os.environ, env), mock.patch.object(app.urllib.request, "urlopen", return_value=stream) as urlopen:
            self.assertEqual(app.chat_once("p"), "- 返事")
        body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(body["reasoning_effort"], "none")


if __name__ == "__main__":
    unittest.main()
