"""제약 판단(F3008) 단위 확인.  실행: python backend/tests/test_judge.py"""
import sys
from datetime import datetime as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.domain.judge import abs_time, judge  # noqa: E402

NIGHT = {  # 2026-11-18 실측 형태: 달이 18:50~01:02 떠 있음
    "date": "2026-11-18", "dark_start": "2026-11-18T18:45", "dark_end": "2026-11-19T05:43",
    "moon_up": [["2026-11-18T18:45", "2026-11-19T01:02"]],
    "windows": [["2026-11-19T01:02", "2026-11-19T05:43"]],
}
NIGHT_IGNORE = {**NIGHT, "windows": [["2026-11-18T18:45", "2026-11-19T05:43"]]}


def fc(states: dict[int, str], partial=False):
    hours = []
    for h in list(range(18, 24)) + list(range(0, 7)):
        day = 18 if h >= 18 else 19
        hours.append({"at": f"2026-11-{day}T{h:02d}:00", "state": states.get(h, "clear")})
    return {"ok": True, "data": {"hours": hours, "covered": [hours[0]["at"], "2026-11-19T07:00"]},
            "meta": {"partial": partial}}


def t(day, h, m=0):
    return D(2026, 11, day, h, m)


def test_abs_time():
    from datetime import date
    assert abs_time(date(2026, 11, 18), "02:00") == t(19, 2)
    assert abs_time(date(2026, 11, 18), "23:00") == t(18, 23)


def test_ok():
    c = judge(night=NIGHT, moon_policy="avoid", forecast=fc({}), min_observe_min=60)
    assert c["status"] == "ok" and c["observe"] == ["2026-11-19T01:02", "2026-11-19T05:43"]


def test_moon_before_return():
    # 02:00 귀가, 귀가 이동 40분 -> 01:20 철수. 달은 01:02 에 짐 -> 원인은 이동이 아니라 달
    c = judge(night=NIGHT, moon_policy="avoid", forecast=fc({}), min_observe_min=60,
              leave_by=t(19, 1, 20), hard_end=t(19, 2), leave_reason="02:00 귀가")
    assert c["status"] == "fail" and c["cause"] == "moon", c


def test_time_by_travel():
    # 달빛 무관, 20:00 귀가, 이동 50분 -> 19:10 철수 -> 25분뿐. 이동이 없으면 75분이었으므로 원인은 time
    c = judge(night=NIGHT_IGNORE, moon_policy="ignore", forecast=fc({}), min_observe_min=60,
              leave_by=t(18, 19, 10), hard_end=t(18, 20), leave_reason="20:00 귀가")
    assert c["status"] == "fail" and c["cause"] == "time", c


def test_dark_short():
    c = judge(night=NIGHT_IGNORE, moon_policy="ignore", forecast=fc({}), min_observe_min=60,
              leave_by=t(18, 19, 0), hard_end=t(18, 19, 30))
    assert c["cause"] == "dark" and "45분" in c["reasons"][0], c


def test_partial_and_weather():
    # 01~06시 구름많음 -> 맑음 구간 부족, 구름많음 포함하면 충분 -> partial
    cloudy = {h: "partly" for h in range(0, 7)}
    c = judge(night=NIGHT, moon_policy="avoid", forecast=fc(cloudy), min_observe_min=60)
    assert c["status"] == "partial", c
    rain = {h: "rain" for h in range(0, 7)}
    c = judge(night=NIGHT, moon_policy="avoid", forecast=fc(rain), min_observe_min=60)
    assert c["status"] == "fail" and c["cause"] == "weather", c


def test_no_forecast_is_unknown_not_ok():
    nf = {"ok": False, "error": {"code": "NO_FORECAST", "message": "예보 범위 밖"}, "meta": {}}
    c = judge(night=NIGHT, moon_policy="avoid", forecast=nf, min_observe_min=60)
    assert c["status"] == "unknown_weather" and c["notes"], c


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(tests)} passed")
