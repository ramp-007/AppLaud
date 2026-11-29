import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import wave
from unittest import mock

import transcribe_summarize as app


class APIKeyTests(unittest.TestCase):
    def test_environment_key_has_priority(self):
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "environment-key"}, clear=True):
            self.assertEqual(app.load_api_key(), "environment-key")

    def test_keychain_key_is_loaded_without_printing(self):
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="keychain-key\n",
            stderr="",
        )
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            app.subprocess, "run", return_value=completed
        ) as run:
            self.assertEqual(app.load_api_key(), "keychain-key")
            arguments = run.call_args.args[0]
            self.assertIn("find-generic-password", arguments)
            self.assertIn("local.applaud.llm", arguments)
            self.assertNotIn("keychain-key", arguments)

    def test_missing_keychain_item_raises_safe_error(self):
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=44,
            stdout="",
            stderr="secret-diagnostic",
        )
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            app.subprocess, "run", return_value=completed
        ):
            with self.assertRaisesRegex(RuntimeError, "キーチェーン"):
                app.load_api_key()



def write_wav(path, seconds, rate=16000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x01" * rate * seconds)


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.src = self.dir / "a.wav"
        write_wav(self.src, 5)

    def tearDown(self):
        self.tmp.cleanup()

    def test_wav_duration_and_slice_use_standard_library(self):
        with mock.patch.object(app, "find_tool", side_effect=AssertionError("ffmpeg not needed for WAV")):
            self.assertEqual(app.audio_duration_ms(self.src), 5000)
            app.export_wav(self.src, self.dir / "b.wav", 1000, 3000)
            self.assertEqual(app.audio_duration_ms(self.dir / "b.wav"), 2000)
            app.export_wav(self.src, self.dir / "c.wav", 4000, 9000)
            self.assertEqual(app.audio_duration_ms(self.dir / "c.wav"), 1000)

    @unittest.skipUnless(shutil.which("ffmpeg") or os.path.exists("/opt/homebrew/bin/ffmpeg"), "ffmpeg がない")
    def test_mp3_is_converted_with_ffmpeg(self):
        mp3 = self.dir / "a.mp3"
        subprocess.run([app.find_tool("ffmpeg"), "-v", "error", "-i", str(self.src), str(mp3)], check=True)
        self.assertAlmostEqual(app.audio_duration_ms(mp3), 5000, delta=100)
        app.export_wav(mp3, self.dir / "d.wav")
        with wave.open(str(self.dir / "d.wav"), "rb") as w:
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 5, delta=0.1)

    def test_missing_ffmpeg_gives_clear_error(self):
        with mock.patch.object(app.shutil, "which", return_value=None), mock.patch.object(app, "FFMPEG_DIRS", ()):
            fake = self.dir / "x.mp3"
            fake.write_bytes(b"ID3")
            with self.assertRaisesRegex(RuntimeError, "ffmpeg"):
                app.audio_duration_ms(fake)


if __name__ == "__main__":
    unittest.main()
