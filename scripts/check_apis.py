"""1일차 기획 검증(명세 2.7): 외부 API 4종 + SSAFY GMS(LLM) 호출 확인.

실행
    python scripts/check_apis.py                 # 전체
    python scripts/check_apis.py kakao kma       # 일부만 (kakao, route, riseset, events, kma, gms)

확인하는 것
    1) 각 API 를 코드로 한 번씩 호출해 응답을 받는다              (도메인 조건 확인)
    2) 제약 판단에 필요한 필드가 응답에 들어 있는지 본다          (Tool 설계 확인)
    3) 결과 없음 / 잘못된 입력일 때 실제 응답이 어떻게 오는지 본다 (실패 코드 설계)
    4) 카카오 좌표 -> 출몰시각/단기예보 입력으로 이어지는지 본다   (설계 시험: Tool 간 값 전달)
    5) LLM 이 Tool 명세를 받고 Tool 호출을 선택하는지 본다        (도구 연결 확인)

결과는 docs/verification/api_check_<시각>.json 에 저장된다. (API 키는 저장하지 않음)
"""
from __future__ import annotations

import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.tools.kma_grid import latlon_to_grid  # noqa: E402

load_dotenv(ROOT / ".env")
sys.stdout.reconfigure(errors="replace")

KST = timezone(timedelta(hours=9))
TIMEOUT = 10
FALLBACK_SITE = {"name": "서울시청(기본값)", "lat": 37.5665, "lon": 126.9780}

RISESET_URL = "https://apis.data.go.kr/B090041/openapi/service/RiseSetInfoService/getLCRiseSetInfo"
EVENTS_URL = "https://apis.data.go.kr/B090041/openapi/service/AstroEventInfoService/getAstroEventInfo"
KMA_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
KAKAO_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
KAKAO_FUTURE_ROUTE_URL = "https://apis-navi.kakaomobility.com/v1/future/directions"


# --------------------------------------------------------------------------- 공통 응답 형식
def ok(data, **extra):
    return {"ok": True, "data": data, **extra}


def fail(code, message, **extra):
    return {"ok": False, "error": {"code": code, "message": message}, **extra}


# data.go.kr 게이트웨이/서비스 오류 -> 우리 실패 코드
_AUTH_MSGS = ("SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED", "UNREGISTERED_IP", "DEADLINE_HAS_EXPIRED")
_RESULT_CODE_MAP = {
    "03": "NO_RESULT",          # NODATA_ERROR
    "10": "INVALID_INPUT",      # INVALID_REQUEST_PARAMETER_ERROR
    "11": "INVALID_INPUT",      # NO_MANDATORY_REQUEST_PARAMETERS_ERROR
    "20": "AUTH_ERROR",
    "22": "RATE_LIMIT",
    "30": "AUTH_ERROR",
    "31": "AUTH_ERROR",
    "32": "AUTH_ERROR",
}


def _map_auth_msg(msg: str) -> str:
    if "LIMITED_NUMBER" in msg:
        return "RATE_LIMIT"
    if any(k in msg for k in _AUTH_MSGS):
        return "AUTH_ERROR"
    return "API_ERROR"


def call_data_go_kr(url: str, params: dict) -> dict:
    key = os.getenv("DATA_GO_KR_KEY")
    if not key:
        return fail("NO_API_KEY", "DATA_GO_KR_KEY 가 .env 에 없습니다")
    try:
        r = requests.get(url, params={"serviceKey": key, **params}, timeout=TIMEOUT)
    except requests.RequestException as e:
        return fail("NETWORK_ERROR", type(e).__name__)

    text = r.text.strip()
    if r.status_code != 200:
        return fail("HTTP_ERROR", f"HTTP {r.status_code}", raw=text[:300])

    try:
        if text.startswith("{"):
            fmt = "json"
            j = json.loads(text)
            resp = j.get("response", {})
            code = str(resp.get("header", {}).get("resultCode", ""))
            msg = resp.get("header", {}).get("resultMsg", "")
            items = resp.get("body", {}).get("items")
            item = items.get("item", []) if isinstance(items, dict) else []
            if isinstance(item, dict):
                item = [item]
            total = resp.get("body", {}).get("totalCount")
        else:
            fmt = "xml"
            root = ET.fromstring(text)
            auth = root.findtext(".//returnAuthMsg")
            if auth:
                return fail(_map_auth_msg(auth), auth, raw=text[:300])
            code = (root.findtext(".//resultCode") or "").strip()
            msg = (root.findtext(".//resultMsg") or "").strip()
            item = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
            total = root.findtext(".//totalCount")
    except (ValueError, ET.ParseError) as e:
        return fail("PARSE_ERROR", type(e).__name__, raw=text[:300])

    if code not in ("00", "0", "0000"):
        return fail(_RESULT_CODE_MAP.get(code, "API_ERROR"), f"{code} {msg}", raw_format=fmt)
    if not item:
        return fail("NO_RESULT", f"결과 0건 ({code} {msg})", raw_format=fmt)
    return ok(item, raw_format=fmt, total=total)


def hhmm(v) -> str | None:
    """천문연 시각 문자열('1741', '1741  ', '----', '') -> 'HH:MM' 또는 None(없음)."""
    s = str(v or "").strip()
    return f"{s[:2]}:{s[2:4]}" if len(s) >= 4 and s[:4].isdigit() else None


# --------------------------------------------------------------------------- 개별 API
def kakao_search(query: str, lat: float | None = None, lon: float | None = None, radius: int | None = None) -> dict:
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        return fail("NO_API_KEY", "KAKAO_REST_API_KEY 가 .env 에 없습니다")
    params = {"query": query, "size": 5}
    if lat is not None and lon is not None:
        params.update({"y": lat, "x": lon, "sort": "distance"})
        if radius:
            params["radius"] = radius
    try:
        r = requests.get(KAKAO_URL, params=params, headers={"Authorization": f"KakaoAK {key}"}, timeout=TIMEOUT)
    except requests.RequestException as e:
        return fail("NETWORK_ERROR", type(e).__name__)
    if r.status_code == 401:
        return fail("AUTH_ERROR", "REST API 키가 잘못되었습니다", raw=r.text[:300])
    if r.status_code == 403:
        code = "SERVICE_DISABLED" if "OPEN_MAP_AND_LOCAL" in r.text else "AUTH_ERROR"
        return fail(code, "카카오맵(로컬) 사용 설정이 꺼져 있을 수 있습니다", raw=r.text[:300])
    if r.status_code != 200:
        return fail("HTTP_ERROR", f"HTTP {r.status_code}", raw=r.text[:300])
    docs = r.json().get("documents", [])
    if not docs:
        return fail("NO_RESULT", f"'{query}' 검색 결과 없음")
    return ok([
        {
            "name": d.get("place_name"),
            "address": d.get("road_address_name") or d.get("address_name"),
            "lat": float(d["y"]),
            "lon": float(d["x"]),
            "url": d.get("place_url"),
            "category": d.get("category_name"),
            "distance_m": d.get("distance") or None,
        }
        for d in docs
    ])


def kakao_drive_time(origin: dict, dest: dict, departure: str) -> dict:
    """카카오모빌리티 미래 운행 길찾기. departure = 'YYYYMMDDHHMM' (출발 예정 시각)."""
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        return fail("NO_API_KEY", "KAKAO_REST_API_KEY 가 .env 에 없습니다")
    params = {
        "origin": f'{origin["lon"]},{origin["lat"]}',
        "destination": f'{dest["lon"]},{dest["lat"]}',
        "departure_time": departure,
        "summary": "true",
    }
    try:
        r = requests.get(KAKAO_FUTURE_ROUTE_URL, params=params, headers={"Authorization": f"KakaoAK {key}"}, timeout=TIMEOUT)
    except requests.RequestException as e:
        return fail("NETWORK_ERROR", type(e).__name__)
    if r.status_code in (401, 403):
        return fail("AUTH_ERROR", f"HTTP {r.status_code}", raw=r.text[:300])
    if r.status_code != 200:
        return fail("HTTP_ERROR", f"HTTP {r.status_code}", raw=r.text[:300])
    routes = r.json().get("routes") or []
    if not routes or routes[0].get("result_code") != 0:
        code = routes[0].get("result_code") if routes else None
        return fail("NO_ROUTE", f"경로 없음 (result_code={code})")
    s = routes[0]["summary"]
    return ok({"duration_min": round(s["duration"] / 60), "distance_km": round(s["distance"] / 1000, 1), "departure": departure})


def kasi_riseset(lat: float, lon: float, ymd: str) -> dict:
    res = call_data_go_kr(RISESET_URL, {
        "locdate": ymd, "latitude": round(lat, 4), "longitude": round(lon, 4), "dnYn": "Y", "_type": "json",
    })
    if not res["ok"]:
        return res
    it = res["data"][0]
    fields = {
        "sunset": hhmm(it.get("sunset")),
        "civil_dusk": hhmm(it.get("civile")),
        "nautical_dusk": hhmm(it.get("naute")),
        "astro_dusk": hhmm(it.get("aste")),      # 저녁 천문박명 종료 -> 관측 시작 후보
        "astro_dawn": hhmm(it.get("astm")),      # 새벽 천문박명 시작 -> 관측 종료 후보
        "sunrise": hhmm(it.get("sunrise")),
        "moonrise": hhmm(it.get("moonrise")),
        "moonset": hhmm(it.get("moonset")),
    }
    missing = [k for k, v in fields.items() if v is None]
    return ok(fields, raw_format=res["raw_format"], raw_keys=sorted(it.keys()), missing_fields=missing)


def kasi_events(year: int, month: int) -> dict:
    res = call_data_go_kr(EVENTS_URL, {"solYear": str(year), "solMonth": f"{month:02d}", "_type": "json"})
    if not res["ok"]:
        return res
    return ok([
        {"date": it.get("locdate"), "time": it.get("astroTime"), "title": it.get("astroTitle"), "event": it.get("astroEvent")}
        for it in res["data"]
    ], raw_format=res["raw_format"])


def kma_base_time(now: datetime) -> tuple[str, str]:
    """가장 최근 발표 시각. 발표(02,05,...,23시) 후 약 10분 뒤부터 조회 가능."""
    t = now - timedelta(minutes=10)
    hours = [h for h in (2, 5, 8, 11, 14, 17, 20, 23) if h <= t.hour]
    if hours:
        return t.strftime("%Y%m%d"), f"{hours[-1]:02d}00"
    return (t - timedelta(days=1)).strftime("%Y%m%d"), "2300"


def kma_forecast(lat: float, lon: float, base_date: str | None = None, base_time: str | None = None) -> dict:
    nx, ny = latlon_to_grid(lat, lon)
    if not base_date:
        base_date, base_time = kma_base_time(datetime.now(KST))
    res = call_data_go_kr(KMA_URL, {
        "pageNo": 1, "numOfRows": 1500, "dataType": "JSON",
        "base_date": base_date, "base_time": base_time, "nx": nx, "ny": ny,
    })
    meta = {"grid": [nx, ny], "base": f"{base_date} {base_time}"}
    if not res["ok"]:
        return {**res, **meta}
    rows = res["data"]
    # 밤 시간대(18~05시)의 하늘상태/강수형태만 요약
    night = {}
    for r in rows:
        if r.get("category") not in ("SKY", "PTY", "POP"):
            continue
        hour = int(str(r["fcstTime"])[:2])
        if hour >= 18 or hour <= 5:
            key = f'{r["fcstDate"]} {r["fcstTime"]}'
            night.setdefault(key, {})[r["category"]] = r["fcstValue"]
    dates = sorted({r["fcstDate"] for r in rows})
    return ok(
        {"forecast_range": [dates[0], dates[-1]] if dates else None,
         "categories": sorted({r["category"] for r in rows}),
         "night_samples": dict(list(sorted(night.items()))[:12])},
        **meta, rows=len(rows),
    )


def gms_check() -> dict:
    key = os.getenv("GMS_KEY")
    if not key:
        return fail("NO_API_KEY", "GMS_KEY 가 .env 에 없습니다")
    try:
        from openai import OpenAI
    except ImportError:
        return fail("NOT_INSTALLED", "pip install -r requirements.txt 를 먼저 실행하세요")
    model = os.getenv("LLM_MODEL", "gpt-4.1-mini")
    client = OpenAI(api_key=key, base_url=os.getenv("GMS_BASE_URL"), timeout=30)
    tools = [{
        "type": "function",
        "function": {
            "name": "get_dark_window",
            "description": "관측할 날짜와 위치가 정해졌고, 그 밤에 하늘이 충분히 어둡고 달이 없는 시간대를 알아야 할 때 호출한다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "관측 날짜 YYYY-MM-DD"},
                    "location": {"type": "string", "description": "관측 지역 이름"},
                },
                "required": ["date", "location"],
            },
        },
    }]
    try:
        r1 = client.chat.completions.create(model=model, messages=[{"role": "user", "content": "한 문장으로 인사해 줘."}])
        r2 = client.chat.completions.create(
            model=model, tools=tools,
            messages=[{"role": "user", "content": "2026-12-13 밤에 양평에서 별 보기 좋은 시간대가 언제야?"}],
        )
    except Exception as e:  # noqa: BLE001 - 확인 스크립트이므로 모든 실패를 코드로 바꿔 보고
        msg = str(e)
        code = "AUTH_ERROR" if "401" in msg or "auth" in msg.lower() else "API_ERROR"
        return fail(code, f"{type(e).__name__}: {msg[:200]}")
    calls = r2.choices[0].message.tool_calls or []
    return ok({
        "model": model,
        "plain_reply": r1.choices[0].message.content,
        "tool_called": [{"name": c.function.name, "args": c.function.arguments} for c in calls],
    })


# --------------------------------------------------------------------------- 실행
def run(selected: set[str]) -> list[dict]:
    now = datetime.now(KST)
    today = now.strftime("%Y%m%d")
    tomorrow = (now + timedelta(days=1)).strftime("%Y%m%d")
    results = []

    def record(name, group, fn, *args, **kwargs):
        t0 = time.perf_counter()
        res = fn(*args, **kwargs)
        res = {"check": name, "group": group, "elapsed_ms": round((time.perf_counter() - t0) * 1000), **res}
        results.append(res)
        status = "OK  " if res["ok"] else "FAIL"
        detail = "" if res["ok"] else f'{res["error"]["code"]}: {res["error"]["message"]}'
        print(f"[{status}] {name:<38} {res['elapsed_ms']:>5}ms  {detail}")
        return res

    # 1) 카카오: 관측지 검색 -> 좌표를 다음 API 입력으로 사용
    site = FALLBACK_SITE
    if "kakao" in selected:
        res = record("kakao: '천문대' 검색", "kakao", kakao_search, "천문대")
        if res["ok"]:
            d = res["data"][0]
            site = {"name": d["name"], "lat": d["lat"], "lon": d["lon"]}
        record("kakao: 결과 없음 케이스", "kakao", kakao_search, "zzqx존재하지않는관측지qq")
    print(f"       -> 이후 호출에 사용할 위치: {site['name']} ({site['lat']:.4f}, {site['lon']:.4f})")

    # 1-1) 카카오모빌리티: 서울시청 -> 관측지, 관측지 -> 서울시청(오늘 밤 01시 출발) 이동 시간
    if "route" in selected:
        tonight_1am = (now + timedelta(days=1)).strftime("%Y%m%d") + "0100"
        go = (now + timedelta(hours=1)).strftime("%Y%m%d%H00")
        record("route: 서울 -> 관측지 (1시간 뒤 출발)", "route", kakao_drive_time, FALLBACK_SITE, site, go)
        record("route: 관측지 -> 서울 (내일 01시 출발)", "route", kakao_drive_time, site, FALLBACK_SITE, tonight_1am)
        record("route: 바다 한가운데 케이스", "route", kakao_drive_time, FALLBACK_SITE, {"lat": 36.0, "lon": 124.0}, go)

    # 2) 천문연 출몰시각: 오늘 + 내일 (새벽 천문박명은 다음 날 값이 필요)
    if "riseset" in selected:
        record(f"riseset: {today}", "riseset", kasi_riseset, site["lat"], site["lon"], today)
        record(f"riseset: {tomorrow}", "riseset", kasi_riseset, site["lat"], site["lon"], tomorrow)
        record("riseset: 잘못된 날짜 케이스", "riseset", kasi_riseset, site["lat"], site["lon"], "20261345")

    # 3) 천문연 천문현상: 이번 달 + 12월(쌍둥이자리 유성우)
    if "events" in selected:
        record(f"events: {now.year}-{now.month:02d}", "events", kasi_events, now.year, now.month)
        record(f"events: {now.year}-12", "events", kasi_events, now.year, 12)

    # 4) 기상청 단기예보: 최신 발표분 + 너무 오래된 발표분(실패 형태 확인)
    if "kma" in selected:
        record("kma: 최신 발표 단기예보", "kma", kma_forecast, site["lat"], site["lon"])
        old = (now - timedelta(days=5)).strftime("%Y%m%d")
        record("kma: 5일 전 발표분 케이스", "kma", kma_forecast, site["lat"], site["lon"], old, "0500")

    # 5) GMS
    if "gms" in selected:
        record("gms: 일반 응답 + Tool 선택", "gms", gms_check)

    return results


def main():
    all_groups = {"kakao", "route", "riseset", "events", "kma", "gms"}
    selected = set(sys.argv[1:]) & all_groups or all_groups
    print(f"== 외부 API 호출 확인 ({datetime.now(KST):%Y-%m-%d %H:%M} KST) ==")
    results = run(selected)

    out_dir = ROOT / "docs" / "verification"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"api_check_{datetime.now(KST):%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n== 요약 ==")
    for g in sorted(selected):
        main_ok = any(r["ok"] for r in results if r["group"] == g)
        print(f"  {g:<8} {'호출 성공' if main_ok else '확인 필요'}")
    print(f"\n상세 결과: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
