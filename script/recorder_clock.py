"""録音機の時計を Mac の時刻に合わせる。

録音機は、ボリュームの一番上にある TXT設定.txt の「TIME:YYYY-MM-DD HH-MM-SS」を、
取り外したあとに読み込んで時計を合わせる。工場の時間帯のまま届き、1時間ずれていた例がある。
"""
import argparse
import datetime
import pathlib
import re
import sys

SETTINGS_FILENAME = "TXT設定.txt"
TIME_LINE = re.compile(rb"TIME:(\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2})")
TIME_FORMAT = "%Y-%m-%d %H-%M-%S"
AHEAD_TOLERANCE = datetime.timedelta(minutes=5)
RECORDING_STEM = re.compile(r"^(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})$")


def set_recorder_time(volume_root, now: datetime.datetime):
    """TIME の行だけを書き換え、前の値を返す。設定ファイルや TIME の行が無ければ None。"""
    path = pathlib.Path(volume_root) / SETTINGS_FILENAME
    if not path.is_file():
        return None
    data = path.read_bytes()
    match = TIME_LINE.search(data)
    if not match:
        return None
    new_value = now.strftime(TIME_FORMAT).encode("ascii")
    path.write_bytes(data[: match.start(1)] + new_value + data[match.end(1):])
    return match.group(1).decode("ascii")


def recordings_ahead_of(names, now: datetime.datetime):
    """録音の名前（開始時刻）が今より先になっているものを返す。録音機の時計が進んでいる印。"""
    ahead = []
    for name in names:
        stem = pathlib.Path(name).stem
        if not RECORDING_STEM.match(stem):
            continue
        start = datetime.datetime.strptime(stem, "%Y-%m-%d-%H-%M-%S")
        if start > now + AHEAD_TOLERANCE:
            ahead.append(stem)
    return ahead


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume_root")
    parser.add_argument("--recordings", nargs="*", default=[])
    args = parser.parse_args(argv)
    now = datetime.datetime.now()
    ahead = recordings_ahead_of(args.recordings, now)
    if ahead:
        print(f"注意: 録音機の時計が進んでいます（今より先の録音: {', '.join(ahead[:3])}）。メモの時刻がずれています。")
    previous = set_recorder_time(args.volume_root, now)
    if previous is None:
        print(f"録音機に {SETTINGS_FILENAME} の TIME の行が無いため、時計は合わせませんでした。")
        return 0
    print(f"録音機の時計を {now:%Y-%m-%d %H:%M:%S} に合わせました（前の設定: {previous}）。取り外すと反映されます。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
