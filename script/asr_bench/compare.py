# 使い方: compare.py 出力先 録音名1,録音名2 モデル1,モデル2,モデル3
import sys, unicodedata, collections, itertools, pathlib
D = pathlib.Path(sys.argv[1])
FILES = sys.argv[2].split(",")
MODELS = {m: m for m in sys.argv[3].split(",")}
W = 30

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

def load(f, m):
    raw, nm = collections.defaultdict(str), collections.defaultdict(str)
    for line in (D / f"{f}.{m}.tsv").read_text().splitlines():
        p = line.split("\t")
        if len(p) < 4 or not p[1]:
            continue
        k = int(float(p[1]) // W)
        raw[k] += p[3]
        nm[k] += norm(p[3])
    return raw, nm

pairs = list(itertools.combinations(MODELS, 2))
tot = {p: [0, 0, 0, 0, 0] for p in pairs}
rows, cand = [], []
for f in FILES:
    data = {k: load(f, m) for k, m in MODELS.items()}
    keys = sorted(set().union(*[set(d[1]) for d in data.values()]))
    for p in pairs:
        a, b = p
        dist = den = only_a = only_b = 0
        for k in keys:
            x, y = data[a][1].get(k, ""), data[b][1].get(k, "")
            dist += lev(x, y)
            den += (len(x) + len(y)) / 2
            if x and not y: only_a += len(x)
            if y and not x: only_b += len(y)
        rows.append((f, p, 1 - dist / den, only_a, only_b))
        t = tot[p]; t[0] += dist; t[1] += den; t[2] += only_a; t[3] += only_b
    for k in keys:
        ns = {m: data[m][1].get(k, "") for m in MODELS}
        avg = sum(len(v) for v in ns.values()) / len(ns)
        if avg < 20:
            continue
        score = sum(lev(ns[a], ns[b]) for a, b in pairs) / avg
        cand.append((score, f, k, {m: data[m][0].get(k, "") for m in MODELS}))

out = ["| 録音 | 組 | 一致率 | 左だけが拾った字数 | 右だけが拾った字数 |", "|---|---|---|---|---|"]
for f, p, r, oa, ob in rows:
    out.append(f"| {f} | {p[0]}-{p[1]} | {r:.1%} | {oa} | {ob} |")
for p, t in tot.items():
    out.append(f"| 3本合計 | {p[0]}-{p[1]} | {1 - t[0] / t[1]:.1%} | {t[2]} | {t[3]} |")
(D / "agreement.md").write_text("\n".join(out) + "\n")
print("\n".join(out))

cand.sort(key=lambda c: -c[0])
md = []
for i, (s, f, k, raw) in enumerate(cand[:12], 1):
    md.append(f"## {i}. {f} {k * W // 60:02d}:{k * W % 60:02d}〜 （食い違い {s:.2f}）")
    for m, t in raw.items():
        md.append(f"- **{m}**: {t}")
    md.append("")
(D / "disagree.md").write_text("\n".join(md))
