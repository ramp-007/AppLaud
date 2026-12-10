#!/bin/zsh
# 使い方: run.sh 出力先 "モデル1 モデル2 ..." 録音1.WAV 録音2.WAV ...
set -u
OUT=$1; MODELS=(${=2}); shift 2
mkdir -p $OUT
for m in $MODELS; do
  speech pull $m > /dev/null 2>&1
  for w in "$@"; do
    f=${w:t:r}
    s=$(date +%s)
    speech asr $m --language ja --vad silero-vad --timestamps $w > $OUT/$f.$m.tsv 2> $OUT/$f.$m.err
    rc=$?
    print "$f\t$m\t$(( $(date +%s) - s ))s\trc=$rc" | tee -a $OUT/times.tsv
  done
done
