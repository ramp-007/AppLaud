import contextlib
import io
import pathlib
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "asr_bench"))
import bench


def write_wav(path, seconds):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * seconds))


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
        fn(*args)
    return out.getvalue()


class TextTest(unittest.TestCase):
    def test_norm_drops_punctuation_space_symbols_and_folds_width(self):
        self.assertEqual(bench.norm("ＡＢ、 c！？ ★１"), "ABc1")

    def test_lev(self):
        self.assertEqual(bench.lev("", "abc"), 3)
        self.assertEqual(bench.lev("kitten", "sitting"), 3)
        self.assertEqual(bench.lev("同じ", "同じ"), 0)

    def test_runaway(self):
        self.assertEqual(bench.runaways("あ" * 8), 1)
        self.assertEqual(bench.runaways("あいう" * 8 + "えお" + "か" * 7), 1)
        self.assertEqual(bench.runaways("ありがとうございます"), 0)


class AssignTest(unittest.TestCase):
    regions = [(0.0, 2.0), (5.0, 7.0), (10.0, 12.0)]

    def test_midpoint_inside_region(self):
        lines = [(0.5, 1.5, "あ"), (4.0, 8.0, "い"), (9.0, 13.0, "う")]
        self.assertEqual(bench.assign(lines, self.regions), ["あ", "い", "う"])

    def test_outside_goes_to_nearest(self):
        lines = [(2.5, 3.0, "あ"), (8.5, 9.5, "い")]
        self.assertEqual(bench.assign(lines, self.regions), ["あ", "", "い"])

    def test_empty_time_follows_previous_line(self):
        lines = [(None, None, "あ"), (5.5, 6.0, "い"), (None, 6.5, "う")]
        self.assertEqual(bench.assign(lines, self.regions), ["あ", "いう", ""])

    def test_join_regions_crossed_by_a_line(self):
        regions = [(0.0, 1.0), (1.5, 2.0), (2.5, 3.0), (5.0, 6.0)]
        joined = bench.join_regions(regions, [[(0.5, 1.8, "あ")], [(1.9, 2.7, "い"), (None, None, "う")]])
        self.assertEqual(joined, [(0.0, 3.0), (5.0, 6.0)])


class ScoreTest(unittest.TestCase):
    def test_agreement(self):
        d, n, ox, oy = bench.agreement(["abcd", "", "xy"], ["abce", "zz", ""])
        self.assertEqual((d, n, ox, oy), (1 + 2 + 2, 4 + 1 + 1, 2, 2))
        self.assertAlmostEqual(bench.rate(d, n), 1 - 5 / 6)

    def test_solo(self):
        segs = {"a": ["あいうえ", "あいう", "かきくけ"], "b": ["", "", "か"], "c": ["", "", ""]}
        self.assertEqual(bench.solo(segs, "a"), (1, 4))
        self.assertEqual(bench.solo(segs, "b"), (0, 0))

    def test_cer(self):
        lines = [(0.0, 2.0, "今日は、"), (2.0, 4.0, "晴れ"), (10.0, 12.0, "外の文")]
        refs = [(0.0, 5.0, "今日は晴れです")]
        self.assertEqual(bench.cer_parts(lines, refs), (2, 7))

    def test_cer_joins_rows_a_line_crosses_and_skips_speech_between_blocks(self):
        refs = [(0.0, 2.0, "今日は"), (2.5, 4.0, "晴れ"), (20.0, 22.0, "明日は雨")]
        lines = [(1.0, 3.5, "今日は晴れ"), (10.0, 12.0, "間の話"), (20.0, 22.0, "明日は飴")]
        self.assertEqual(bench.cer_parts(lines, refs), (1, 9))


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = pathlib.Path(self.tmp.name)
        self.out = self.d / "out"
        self.out.mkdir()
        write_wav(self.d / "rec.WAV", 2)
        self.manifest = self.d / "manifest.tsv"
        self.manifest.write_text(f"# 録音\t種類\n\n{self.d / 'rec.WAV'}\t会議\n", encoding="utf-8")
        self.calls = []
        self.orig = bench.call

        def fake(args):
            self.calls.append(args)
            if args[1] == "vad":
                return 0, "rec.WAV\t0.0\t1.0\n", ""
            return 0, f"rec.WAV\t0.1\t0.9\t{args[2]}の文\n", "log"

        bench.call = fake

    def tearDown(self):
        bench.call = self.orig
        self.tmp.cleanup()

    def run_cmd(self, *args):
        return quiet(bench.main, list(args))

    def test_run_skips_existing_tsv_and_vad(self):
        (self.out / "rec.vad.tsv").write_text("rec.WAV\t0.0\t1.0\n", encoding="utf-8")
        (self.out / "rec.m1.tsv").write_text("既存", encoding="utf-8")
        self.run_cmd("run", "--out", str(self.out), "--models", "m1,m2", "--manifest", str(self.manifest))
        self.assertEqual([c[2] for c in self.calls], ["m2"])
        self.assertEqual((self.out / "rec.m1.tsv").read_text(encoding="utf-8"), "既存")
        self.assertEqual((self.out / "rec.m2.err").read_text(encoding="utf-8"), "log")
        row = (self.out / "runs.tsv").read_text(encoding="utf-8").strip().split("\t")
        self.assertEqual((row[0], row[1], row[3], row[4]), ("rec", "m2", "0", "2.0"))

    def test_run_force_and_vad_once(self):
        (self.out / "rec.m1.tsv").write_text("既存", encoding="utf-8")
        self.run_cmd("run", "--out", str(self.out), "--models", "m1", "--manifest", str(self.manifest), "--force")
        self.assertEqual([c[1] for c in self.calls], ["vad", "asr"])
        self.assertIn("m1の文", (self.out / "rec.m1.tsv").read_text(encoding="utf-8"))

    def test_compare_without_runs_tsv(self):
        self.run_cmd("run", "--out", str(self.out), "--models", "m1,m2,m3", "--manifest", str(self.manifest))
        (self.out / "runs.tsv").unlink()
        text = self.run_cmd("compare", "--out", str(self.out), "--models", "m1,m2,m3", "--manifest", str(self.manifest))
        self.assertIn("runs.tsv に記録が無い", text)
        self.assertEqual(text, (self.out / "report.md").read_text(encoding="utf-8"))
        (self.out / "runs.tsv").write_text("", encoding="utf-8")
        self.assertIn("runs.tsv に記録が無い", self.run_cmd("compare", "--out", str(self.out), "--models", "m1,m2", "--manifest", str(self.manifest)))

    def test_compare_report_with_refs(self):
        self.run_cmd("run", "--out", str(self.out), "--models", "m1,m2", "--manifest", str(self.manifest))
        refs = self.d / "refs"
        self.run_cmd("draft-ref", "--out", str(self.out), "--model", "m1", "--recording", "rec",
                     "--start", "0", "--end", "1", "--refs", str(refs))
        text = self.run_cmd("compare", "--out", str(self.out), "--models", "m1,m2", "--manifest", str(self.manifest),
                            "--refs", str(refs))
        self.assertIn("| m1 と m2 | 75.0% |", text)
        self.assertIn("| m1 | 0.0% | 4 |", text)
        self.assertIn("| m2 | 25.0% | 4 |", text)
        self.assertIn("| 会議 |", text)

    def test_speed_uses_last_run_per_recording(self):
        (self.out / "runs.tsv").write_text(
            "rec\tm1\t100.0\t1\t60.0\nrec\tm1\t20.0\t0\t60.0\nrec2\tm1\t10.0\t0\t30.0\nrec\tm9\t1.0\t0\t60.0\n",
            encoding="utf-8")
        self.assertEqual(bench.speed_rows(self.out, ["m1", "m2"]), [("m1", "3.0 倍速", 0, 2)])

    def test_draft_ref_does_not_overwrite(self):
        (self.out / "rec.m1.tsv").write_text(
            "rec.WAV\t0.0\t1.0\tはい\nrec.WAV\t5.0\t6.0\t外\n", encoding="utf-8")
        refs = self.d / "refs"
        args = ["draft-ref", "--out", str(self.out), "--model", "m1", "--recording", "rec",
                "--start", "0", "--end", "2", "--refs", str(refs)]
        self.run_cmd(*args)
        ref = refs / "rec.ref.tsv"
        self.assertEqual(ref.read_text(encoding="utf-8"), bench.REF_HEADER + "\n0.000\t1.000\tはい\n")
        ref.write_text("直した", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.run_cmd(*args)
        self.assertEqual(ref.read_text(encoding="utf-8"), "直した")


if __name__ == "__main__":
    unittest.main()
