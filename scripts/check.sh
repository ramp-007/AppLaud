#!/bin/zsh
set -euo pipefail

ROOT="${0:A:h:h}"
LOG_DIR="$ROOT/.tmp_check"
mkdir -p "$LOG_DIR"

run_check() {
  local name="$1"
  shift
  printf '%s ... ' "$name"
  if "$@" >"$LOG_DIR/$name.log" 2>&1; then
    print 'OK'
  else
    local exit_code=$?
    print 'FAILED'
    tail -n 80 "$LOG_DIR/$name.log"
    print "完全なログ: $LOG_DIR/$name.log"
    exit "$exit_code"
  fi
}

if [[ ! -x "$ROOT/.venv/bin/python3" ]]; then
  print 'エラー: .venv/bin/python3 がありません。先に仮想環境を作ってください。'
  exit 1
fi

run_check swift-test swift test --package-path "$ROOT"
run_check swift-build swift build --package-path "$ROOT"
run_check settings-app "$ROOT/scripts/build_settings_app.sh"
run_check shell-syntax /bin/zsh -n "$ROOT/script/config.sh" "$ROOT/script/file_mover.sh"
run_check python-compile "$ROOT/.venv/bin/python3" -X utf8 -m py_compile "$ROOT/script/transcribe_summarize.py"
run_check python-test "$ROOT/.venv/bin/python3" -X utf8 -m unittest discover -s "$ROOT/script" -p 'test_*.py' -v

print 'すべての検査が通りました。'
