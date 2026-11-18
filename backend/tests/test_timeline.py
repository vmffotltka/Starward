"""구간 연산 · 밤 계산 단위 확인.  실행: python backend/tests/test_timeline.py"""
import sys
from datetime import date, datetime as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.domain import timeline as tl  # noqa: E402
from app.tools.dark_windows import compute_night  # noqa: E402


def t(h, m=0, day=18):
    return D(2026, 11, day, h, m)


def test_intersect_subtract():
    a = [(t(18), t(23))]
    b = [(t(20), t(21)), (t(22), t(23, 30))]
    assert tl.intersect(a, b) == [(t(20), t(21)), (t(22), t(23))]
    assert tl.subtract(a, b) == [(t(18), t(20)), (t(21), t(22))]
    assert tl.normalize([(t(1), t(2)), (t(2), t(3)), (t(5), t(5))]) == [(t(1), t(3))]
    assert tl.longest([(t(1), t(2)), (t(3), t(6))]) == (t(3), t(6))


def test_moon_up_rise_before_dark():
    # 11/18 실측: 월출 13:28, 그날 월몰 없음, 11/19 00:57 월몰, 13:52 월출
    start, end = t(18, 45), t(5, 38, 19)
    ev = [(t(13, 28), "rise"), (t(0, 57, 19), "set"), (t(13, 52, 19), "rise")]
    assert tl.moon_up_intervals(start, end, ev) == [(start, t(0, 57, 19))]


def test_moon_up_infer_from_first_event():
    # dark 시작 전 사건이 없고 첫 사건이 월몰 -> 시작 시점엔 떠 있었다
    start, end = t(18), t(5, day=19)
    assert tl.moon_up_intervals(start, end, [(t(21), "set")]) == [(start, t(21))]
    # 첫 사건이 월출 -> 시작 시점엔 져 있었다
    assert tl.moon_up_intervals(start, end, [(t(2, day=19), "rise")]) == [(t(2, day=19), end)]
    assert tl.moon_up_intervals(start, end, []) is None


def test_compute_night_real_20261118():
    r0 = {"aste": "1845", "astm": "0536", "moonrise": "1328", "moonset": "", "sunset": "1714"}
    r1 = {"aste": "1844", "astm": "0538", "moonrise": "1352", "moonset": "0057", "sunrise": "0709"}
    n = compute_night(date(2026, 11, 18), r0, r1, "avoid")
    assert n["dark_start"] == "2026-11-18T18:45" and n["dark_end"] == "2026-11-19T05:38"
    assert n["windows"] == [["2026-11-19T00:57", "2026-11-19T05:38"]]
    assert n["longest_minutes"] == 281
    n2 = compute_night(date(2026, 11, 18), r0, r1, "ignore")
    assert n2["windows"] == [["2026-11-18T18:45", "2026-11-19T05:38"]]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(tests)} passed")
