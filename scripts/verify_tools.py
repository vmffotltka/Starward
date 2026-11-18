"""명세 4.1 Tool 확인 (F3001 ~ F3004) — 실제 API 로 실행.

실행: python scripts/verify_tools.py
결과: docs/verification/tools_check_<시각>.json
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.config import now_kst  # noqa: E402
from app.tools import cache, registry  # noqa: E402
from app.tools.sites import resolve_place  # noqa: E402

results: list[dict] = []


def check(name: str, tool: str, args: dict, expect: str = "ok", extra=None) -> dict:
    """expect: 'ok' 또는 기대하는 실패 코드. extra(res) -> (bool, 설명) 로 추가 조건 확인."""
    res = registry.call(tool, args)
    got = "ok" if res["ok"] else res["error"]["code"]
    passed = got == expect
    note = "" if res["ok"] else res["error"]["message"]
    if passed and extra:
        passed, note = extra(res)
    results.append({"check": name, "tool": tool, "args": args, "expect": expect, "got": got,
                    "pass": passed, "note": note, "response": res})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<44} expect={expect:<13} got={got:<13} {note}")
    return res


def main():
    cache.clear()
    now = now_kst()
    today = now.date()
    print(f"== Tool 확인 ({now:%Y-%m-%d %H:%M} KST) ==\n")

    # 1) 등록한 Tool 목록 (이름·설명·입력 스키마)
    print("-- 등록된 Tool --")
    described = registry.describe()
    for t in described:
        req = [k for k, v in t["inputs"].items() if v["required"]]
        print(f"  {t['name']:<26} {t['kind']:<8} {t['requirement']:<13} 필수 입력={req}")
    print()

    # 2) 출발지 좌표 (실행 흐름이 직접 처리하는 값 -> Tool 아님)
    origin = resolve_place("서울시청")
    print(f"출발지: {origin['name']} ({origin['lat']:.4f}, {origin['lon']:.4f})\n")

    # 3) 정상 호출 + Tool 간 값 전달
    print("-- 정상 호출과 값 전달 --")
    sites = check("관측지 검색 (서울시청 기준 30~120km)", "search_observation_sites",
                  {"query": "천문대", "origin_lat": origin["lat"], "origin_lon": origin["lon"], "min_km": 30, "max_km": 120},
                  extra=lambda r: (all(30 <= s["distance_km"] <= 120 for s in r["data"]["sites"]),
                                   f'{len(r["data"]["sites"])}곳: ' + ", ".join(f'{s["name"]}({s["distance_km"]}km)' for s in r["data"]["sites"])))
    site = sites["data"]["sites"][0] if sites["ok"] else {"name": "서울시청", "lat": origin["lat"], "lon": origin["lon"]}

    d0, d1 = today.isoformat(), (today + timedelta(days=1)).isoformat()
    dark = check(f"어두운 시간 ({site['name']} 좌표로)", "get_dark_windows",
                 {"lat": site["lat"], "lon": site["lon"], "dates": [d0, d1]},
                 extra=lambda r: (True, " / ".join(f'{n["date"]}: {n["windows"]}' for n in r["data"]["nights"])))
    check("같은 요청 재호출 -> 캐시 재사용", "get_dark_windows",
          {"lat": site["lat"], "lon": site["lon"], "dates": [d0, d1]},
          extra=lambda r: (r["meta"]["api_calls"] == 0 and r["meta"]["cache_hits"] > 0,
                           f'api_calls={r["meta"]["api_calls"]}, cache_hits={r["meta"]["cache_hits"]}'))
    check("천문현상 12월 '유성우'", "get_astro_events", {"year": today.year, "month": 12, "keyword": "유성우"},
          extra=lambda r: (bool(r["data"]["events"]), "; ".join(f'{e["date"]} {e["time"]} {e["name"]}' for e in r["data"]["events"])))
    check(f"단기예보 ({site['name']}, 오늘 밤)", "get_sky_forecast", {"lat": site["lat"], "lon": site["lon"], "date": d0},
          extra=lambda r: (True, ", ".join(f'{h["at"][11:16]} {h["state"]}' for h in r["data"]["hours"][:8]) + " ..."))

    if dark["ok"]:
        n0 = dark["data"]["nights"][0]
        check(f"볼거리 ({site['name']}, 오늘 밤 어두운 시간)", "get_sky_targets",
              {"lat": site["lat"], "lon": site["lon"], "start": n0["dark_start"], "end": n0["dark_end"]},
              extra=lambda r: (bool(r["data"]["targets"]) and all(n0["dark_start"] <= t["best_at"] <= n0["dark_end"] and t["alt"] >= 5
                                                                  for t in r["data"]["targets"]),
                               ", ".join(f'{t["name"]} {t["best_at"][11:16]} {t["dir"]} {t["alt"]}°' for t in r["data"]["targets"][:5])))
    check("볼거리: 관측 구간이 16시간 넘음 -> INVALID_INPUT", "get_sky_targets",
          {"lat": 37.5, "lon": 127.0, "start": f"{d0}T00:00", "end": f"{d1}T20:00"}, expect="INVALID_INPUT")
    check("볼거리: 시간 누락 -> MISSING_ARG", "get_sky_targets", {"lat": 37.5, "lon": 127.0}, expect="MISSING_ARG")

    win_end = dark["data"]["nights"][0]["windows"][-1][1] if dark["ok"] and dark["data"]["nights"][0]["windows"] else None
    check("이동 시간 서울 -> 관측지 (지금 출발)", "get_drive_time",
          {"from_lat": origin["lat"], "from_lon": origin["lon"], "to_lat": site["lat"], "to_lon": site["lon"]},
          extra=lambda r: (True, f'{r["data"]["duration_min"]}분 / {r["data"]["distance_km"]}km'))
    if win_end:
        check(f"이동 시간 관측지 -> 서울 ({win_end} 출발)", "get_drive_time",
              {"from_lat": site["lat"], "from_lon": site["lon"], "to_lat": origin["lat"], "to_lon": origin["lon"], "depart_at": win_end},
              extra=lambda r: (r["data"]["depart_at"] == win_end, f'{r["data"]["duration_min"]}분, 도착 {r["data"]["arrive_at"]}'))
    print()

    # 4) 기본값 · 추정 표시
    print("-- 기본값과 추정 표시 --")
    check("날짜 생략 -> 오늘부터 3밤 기본값", "get_dark_windows", {"lat": site["lat"], "lon": site["lon"]},
          extra=lambda r: (r["meta"]["defaulted"] and len(r["data"]["nights"]) == 3, r["meta"]["default_note"]))
    # 예보 끝 시각은 발표 시각마다 달라지므로, 예보가 끝나는 날짜의 전날 밤(일부만 예보)을 찾아서 확인
    probe = registry.call("get_sky_forecast", {"lat": site["lat"], "lon": site["lon"], "date": (today + timedelta(days=10)).isoformat()})
    fc_end = (probe["meta"].get("forecast_range") or [None, None])[1]
    if fc_end:
        from app.domain.timeline import parse_dt
        end_dt = parse_dt(fc_end)
        edge = (end_dt.date() - timedelta(days=1)) if end_dt.hour < 7 else end_dt.date()
        check(f"예보 끝자락 밤({edge}, 예보 끝 {fc_end}) -> 일부만 예보", "get_sky_forecast",
              {"lat": site["lat"], "lon": site["lon"], "date": edge.isoformat()},
              extra=lambda r: (r["meta"]["partial"] and r["meta"]["estimated"], r["meta"]["estimate_note"]))
    check("이미 지난 출발 시각 -> 지금 기준 + 추정 표시", "get_drive_time",
          {"from_lat": origin["lat"], "from_lon": origin["lon"], "to_lat": site["lat"], "to_lon": site["lon"],
           "depart_at": (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")},
          extra=lambda r: (r["meta"]["estimated"], r["meta"]["estimate_note"]))
    print()

    # 5) 실패 응답 (예외가 밖으로 나오지 않고 실패 형식으로)
    print("-- 실패 응답 --")
    far = (today + timedelta(days=26)).isoformat()
    check(f"예보 범위 밖({far}) -> NO_FORECAST", "get_sky_forecast", {"lat": site["lat"], "lon": site["lon"], "date": far}, "NO_FORECAST")
    check("검색 결과 없음 -> NO_RESULT", "search_observation_sites", {"query": "zzqx존재하지않는관측지qq"}, "NO_RESULT")
    check("반경 안에 없음 -> NO_RESULT", "search_observation_sites",
          {"query": "천문대", "origin_lat": origin["lat"], "origin_lon": origin["lon"], "max_km": 1}, "NO_RESULT")
    check("현상 없음 -> NO_RESULT", "get_astro_events", {"year": today.year, "month": 12, "keyword": "없는현상xyz"}, "NO_RESULT")
    check("바다 한가운데 -> NO_ROUTE", "get_drive_time",
          {"from_lat": origin["lat"], "from_lon": origin["lon"], "to_lat": 36.0, "to_lon": 124.5}, "NO_ROUTE")
    check("잘못된 날짜 -> INVALID_INPUT", "get_dark_windows", {"lat": 37.5, "lon": 127.0, "dates": ["2026-13-45"]}, "INVALID_INPUT")
    check("좌표 범위 밖 -> INVALID_INPUT", "get_sky_forecast", {"lat": 10.0, "lon": 127.0, "date": d0}, "INVALID_INPUT")
    check("필수 인자 누락 -> MISSING_ARG", "get_drive_time", {"from_lat": 37.5}, "MISSING_ARG")
    check("등록되지 않은 Tool -> INVALID_INPUT", "no_such_tool", {}, "INVALID_INPUT")

    cache.clear()
    saved = {k: os.environ.pop(k, None) for k in ("DATA_GO_KR_KEY", "KAKAO_REST_API_KEY")}
    try:
        check("키 없음 -> NO_API_KEY (출몰시각)", "get_dark_windows", {"lat": 37.5, "lon": 127.0, "dates": [d0]}, "NO_API_KEY")
        check("키 없음 -> NO_API_KEY (단기예보)", "get_sky_forecast", {"lat": 37.5, "lon": 127.0, "date": d0}, "NO_API_KEY")
        check("키 없음 -> NO_API_KEY (관측지 검색)", "search_observation_sites", {"query": "천문대"}, "NO_API_KEY")
        check("키 없음 -> NO_API_KEY (이동 시간)", "get_drive_time",
              {"from_lat": 37.5, "from_lon": 127.0, "to_lat": 37.6, "to_lon": 127.4}, "NO_API_KEY")
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v

    out_dir = ROOT / "docs" / "verification"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"tools_check_{now:%Y%m%d_%H%M}.json"
    out.write_text(json.dumps({"registered_tools": described, "checks": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(r["pass"] for r in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
