import argparse
import collections
import itertools
import os
import pathlib
import re
import subprocess
import sys
import time
import unicodedata
import wave

RUNAWAY = re.compile(r"(.{1,6}?)\1{7,}")
REF_HEADER = "# 録音を聞いて TEXT を正しく直す。行の追加・削除も可"


def call(args):
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def speech_bin():
    return os.environ.get("SPEECH_BIN", "speech")


def norm(s):
    s = unicodedata.normalize("NFKC", s)
    return "".join(c for c in s if unicodedata.category(c)[0] not in "PZS")


def lev(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def data_lines(path):
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            yield line.split("\t")


def read_manifest(path):
    out = []
    for p in data_lines(path):
        wav = pathlib.Path(p[0])
        out.append((wav, wav.stem, p[1] if len(p) > 1 and p[1] else "未分類"))
    return out


def num(s):
    s = s.strip()
    return float(s) if s else None


def read_asr(path):
    out = []
    for p in data_lines(path):
        if len(p) < 4:
            continue
        out.append((num(p[1]), num(p[2]), "\t".join(p[3:])))
    return out


def read_vad(path):
    return [(float(p[1]), float(p[2])) for p in data_lines(path) if len(p) >= 3]


def read_ref(path):
    return [(float(p[0]), float(p[1]), "\t".join(p[2:])) for p in data_lines(path) if len(p) >= 3]


def mids(lines):
    out, last = [], None
    for s, e, _ in lines:
        if s is not None and e is not None:
            last = (s + e) / 2
        out.append(last)
    return out


def region_of(mid, regions):
    if mid is None or not regions:
        return 0
    for i, (s, e) in enumerate(regions):
        if s <= mid <= e:
            return i
    return min(range(len(regions)), key=lambda i: max(regions[i][0] - mid, mid - regions[i][1]))


def join_regions(regions, line_lists):
    spans = [(s, e) for lines in line_lists for s, e, _ in lines if s is not None and e is not None]
    out = []
    for a, b in regions:
        if out and any(s < out[-1][1] and e > a for s, e in spans):
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def assign(lines, regions):
    segs = [""] * max(1, len(regions))
    for (_, _, text), m in zip(lines, mids(lines)):
        segs[region_of(m, regions)] += text
    return segs


def agreement(xs, ys):
    d = n = only_x = only_y = 0
    for x, y in zip(xs, ys):
        d += lev(x, y)
        n += (len(x) + len(y)) / 2
        if x and not y:
            only_x += len(x)
        if y and not x:
            only_y += len(y)
    return d, n, only_x, only_y


def rate(d, n):
    return 1 - d / n if n else 1.0


def solo(segs_by_model, model):
    count = chars = 0
    others = [m for m in segs_by_model if m != model]
    for i, s in enumerate(segs_by_model[model]):
        if len(s) >= 4 and all(not segs_by_model[o][i] for o in others):
            count += 1
            chars += len(s)
    return count, chars


def runaways(text):
    return sum(1 for _ in RUNAWAY.finditer(text))


def cer_parts(lines, refs):
    spans = [(s, e) for s, e, _ in refs]
    hits = [(s, e, t) for (s, e, t), m in zip(lines, mids(lines))
            if m is not None and any(a <= m <= b or (s is not None and e is not None and s < b and e > a) for a, b in spans)]
    groups = join_regions(spans, [hits])
    hyp = [norm(x) for x in assign(hits, groups)]
    ref = [norm(x) for x in assign(refs, groups)]
    return sum(lev(x, y) for x, y in zip(hyp, ref)), sum(len(y) for y in ref)


def mmss(t):
    t = int(t)
    return f"{t // 60:02d}:{t % 60:02d}"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def pct(x):
    return f"{x:.1%}"


def cmd_run(a):
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    models = a.models.split(",")
    recs = read_manifest(a.manifest)
    sp = speech_bin()
    for wav, name, _ in recs:
        vad = out / f"{name}.vad.tsv"
        if vad.exists():
            continue
        rc, so, se = call([sp, "vad", "silero-vad", str(wav)])
        if rc != 0:
            print(f"vad が失敗した: {name}（終了コード {rc}）\n{se}", file=sys.stderr)
            continue
        vad.write_text(so, encoding="utf-8")
    for m in models:
        for wav, name, _ in recs:
            tsv = out / f"{name}.{m}.tsv"
            if tsv.exists() and not a.force:
                print(f"飛ばす（既にある）: {tsv.name}")
                continue
            t0 = time.monotonic()
            rc, so, se = call([sp, "asr", m, "--language", "ja", "--vad", "silero-vad", "--timestamps", str(wav)])
            sec = time.monotonic() - t0
            tsv.write_text(so, encoding="utf-8")
            (out / f"{name}.{m}.err").write_text(se, encoding="utf-8")
            with wave.open(str(wav)) as w:
                dur = w.getnframes() / w.getframerate()
            with open(out / "runs.tsv", "a", encoding="utf-8") as f:
                f.write(f"{name}\t{m}\t{sec:.1f}\t{rc}\t{dur:.1f}\n")
            print(f"{name}\t{m}\t{sec:.1f} 秒\t終了コード {rc}")


def speed_rows(out, models):
    p = out / "runs.tsv"
    if not p.exists():
        return []
    last = {}
    for r in data_lines(p):
        if len(r) >= 5 and r[1] in models:
            last[(r[0], r[1])] = r
    acc = {m: [0.0, 0.0, 0, 0] for m in models}
    for r in last.values():
        t = acc[r[1]]
        t[0] += float(r[4])
        t[1] += float(r[2])
        t[2] += r[3] != "0"
        t[3] += 1
    return [(m, f"{t[0] / t[1]:.1f} 倍速" if t[1] else "-", t[2], t[3]) for m, t in acc.items() if t[3]]


def cmd_compare(a):
    out = pathlib.Path(a.out)
    models = a.models.split(",")
    pairs = list(itertools.combinations(models, 2))
    refdir = pathlib.Path(a.refs) if a.refs else None
    by_rec, by_kind, total = [], collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0])), collections.defaultdict(lambda: [0, 0, 0, 0])
    solos = {m: [0, 0] for m in models}
    loops = {m: 0 for m in models}
    cers, cer_tot = [], {m: [0, 0] for m in models}
    cand = []
    names, region_notes = [], []
    for wav, name, kind in read_manifest(a.manifest):
        vad = out / f"{name}.vad.tsv"
        missing = [p.name for p in [vad] + [out / f"{name}.{m}.tsv" for m in models] if not p.exists()]
        if missing:
            print(f"飛ばす（ファイルが無い）: {name}: {', '.join(missing)}", file=sys.stderr)
            continue
        names.append(name)
        lines = {m: read_asr(out / f"{name}.{m}.tsv") for m in models}
        regions = join_regions(read_vad(vad), lines.values())
        longest = max((e - s for s, e in regions), default=0)
        region_notes.append(f"{name}: {len(regions)} 区間（最長 {longest:.0f} 秒）")
        raw = {m: assign(lines[m], regions) for m in models}
        segs = {m: [norm(s) for s in raw[m]] for m in models}
        for x, y in pairs:
            d, n, ox, oy = agreement(segs[x], segs[y])
            by_rec.append((name, kind, f"{x} と {y}", pct(rate(d, n)), ox, oy))
            k = by_kind[kind][(x, y)]
            k[0] += d
            k[1] += n
            t = total[(x, y)]
            t[0] += d
            t[1] += n
            t[2] += ox
            t[3] += oy
        for m in models:
            c, ch = solo(segs, m)
            solos[m][0] += c
            solos[m][1] += ch
            loops[m] += runaways("".join(segs[m]))
        if refdir and (refdir / f"{name}.ref.tsv").exists():
            refs = read_ref(refdir / f"{name}.ref.tsv")
            for m in models:
                d, n = cer_parts(lines[m], refs)
                cers.append((name, m, pct(d / n) if n else "-", n))
                cer_tot[m][0] += d
                cer_tot[m][1] += n
        if len(models) >= 3:
            for i in range(len(regions)):
                avg = sum(len(segs[m][i]) for m in models) / len(models)
                if avg >= 20:
                    score = sum(lev(segs[x][i], segs[y][i]) for x, y in pairs) / avg
                    cand.append((score, name, regions[i], {m: raw[m][i] for m in models}))

    rep = [f"# 文字起こしの比べ（録音 {len(names)} 本: {', '.join(names) or 'なし'}）", ""]
    rep += ["## 一致率（発話区間ごと）", "",
            "どれかのモデルの 1 行がまたぐ vad 区間はつないでから比べる。つなぎ方は --models の組み合わせで変わる。", ""]
    rep += [f"- {n}" for n in region_notes] + [""]
    rep += table(["組", "一致率", "左だけが拾った字数", "右だけが拾った字数"],
                 [(f"{x} と {y}", pct(rate(*total[(x, y)][:2])), total[(x, y)][2], total[(x, y)][3]) for x, y in pairs])
    rep += ["", "### 種類ごと", ""]
    rep += table(["種類", "組", "一致率"],
                 [(kind, f"{x} と {y}", pct(rate(*v))) for kind, d in by_kind.items() for (x, y), v in d.items()])
    rep += ["", "### 録音ごと", ""]
    rep += table(["録音", "種類", "組", "一致率", "左だけが拾った字数", "右だけが拾った字数"], by_rec)
    rep += ["", "## モデルごとの癖", ""]
    rep += table(["モデル", "独り言の区間（他のモデルが 0 字）", "その字数", "繰り返しの暴走"],
                 [(m, solos[m][0], solos[m][1], loops[m]) for m in models])
    rep += ["", "## 速さ（runs.tsv）", ""]
    sp = speed_rows(out, models)
    rep += table(["モデル", "速さ", "終了コードが 0 以外", "録音の数"], sp) if sp else ["runs.tsv に記録が無い"]
    rep += ["", "## 正解との誤り率（CER）", ""]
    if cers:
        rep += table(["モデル", "CER", "正解の字数"],
                     [(m, pct(t[0] / t[1]) if t[1] else "-", t[1]) for m, t in cer_tot.items()])
        rep += ["", "### 録音ごと", ""]
        rep += table(["録音", "モデル", "CER", "正解の字数"], cers)
    else:
        rep += ["正解（<録音名>.ref.tsv）が無い" if refdir else "--refs を付けていない"]
    text = "\n".join(rep) + "\n"
    (out / "report.md").write_text(text, encoding="utf-8")
    print(text, end="")

    if len(models) >= 3:
        cand.sort(key=lambda c: -c[0])
        md = []
        for i, (s, name, (rs, re_), raw) in enumerate(cand[:12], 1):
            md.append(f"## {i}. {name} {mmss(rs)}〜{mmss(re_)} （食い違い {s:.2f}）")
            md += [f"- **{m}**: {t}" for m, t in raw.items()]
            md.append("")
        (out / "disagree.md").write_text("\n".join(md), encoding="utf-8")


def cmd_draft_ref(a):
    dst = pathlib.Path(a.refs) / f"{a.recording}.ref.tsv"
    if dst.exists():
        sys.exit(f"既にあるので上書きしない: {dst}")
    rows = [REF_HEADER]
    for s, e, text in read_asr(pathlib.Path(a.out) / f"{a.recording}.{a.model}.tsv"):
        if s is not None and e is not None and a.start <= (s + e) / 2 <= a.end:
            rows.append(f"{s:.3f}\t{e:.3f}\t{text}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"書いた: {dst}（{len(rows) - 1} 行）")


def main(argv=None):
    ap = argparse.ArgumentParser(description="文字起こしモデルを比べる")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="vad と文字起こしを走らせる")
    r.add_argument("--out", required=True)
    r.add_argument("--models", required=True)
    r.add_argument("--manifest", required=True)
    r.add_argument("--force", action="store_true")
    r.set_defaults(fn=cmd_run)
    c = sub.add_parser("compare", help="結果を比べて report.md を書く")
    c.add_argument("--out", required=True)
    c.add_argument("--models", required=True)
    c.add_argument("--manifest", required=True)
    c.add_argument("--refs")
    c.set_defaults(fn=cmd_compare)
    d = sub.add_parser("draft-ref", help="正解の叩き台を作る")
    d.add_argument("--out", required=True)
    d.add_argument("--model", required=True)
    d.add_argument("--recording", required=True)
    d.add_argument("--start", type=float, required=True)
    d.add_argument("--end", type=float, required=True)
    d.add_argument("--refs", required=True)
    d.set_defaults(fn=cmd_draft_ref)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
