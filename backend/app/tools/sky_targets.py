"""관측 대상 계산 Tool (로컬) — 그 장소·그 시간대 하늘에 무엇이 떠 있는지.

외부 API 없이 천체 위치를 계산한다 (PyEphem: 행성·달 궤도 요소 + J2000 좌표 목록).
관측 구간을 30분 간격으로 훑어 고도가 충분한 대상만 고르고, 가장 높이 뜨는 시각·방향을 돌려준다.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import ephem
from pydantic import BaseModel, Field, model_validator

from ..domain import timeline as tl
from .base import CallStats, Tool, ToolError, ok

STEP_MIN = 30
KST = timedelta(hours=9)

# 행성: (ephem 클래스, key, 이름, 보는 법, 한 줄 안내, 최소 고도)  — key 는 화면이 사진·그림을 찾는 이름
PLANETS = [
    (ephem.Venus, "venus", "금성", "맨눈", "해 진 뒤·뜨기 전 가장 밝게 빛나는 별", 5),
    (ephem.Jupiter, "jupiter", "목성", "맨눈", "쌍안경으로 보면 옆에 작은 위성 4개가 줄지어 보임", 10),
    (ephem.Saturn, "saturn", "토성", "맨눈", "작은 망원경으로도 고리가 보임", 10),
    (ephem.Mars, "mars", "화성", "맨눈", "붉은빛으로 반짝이지 않는 별", 10),
    (ephem.Mercury, "mercury", "수성", "맨눈", "지평선 가까이 잠깐 보여 낮은 시야가 필요", 5),
    (ephem.Uranus, "uranus", "천왕성", "쌍안경", "청록색 점 — 위치를 알고 찾아야 함", 20),
]

# 성단·성운·은하 (J2000): key, 이름, 적경(시), 적위(도), 보는 법, 안내, 달빛에 약함
DEEP_SKY = [
    ("m45", "플레이아데스 성단 (M45, 좀생이별)", 3.79, 24.12, "맨눈", "맨눈으로 6~7개, 쌍안경으로 수십 개의 푸른 별 무리", False),
    ("m31", "안드로메다 은하 (M31)", 0.712, 41.27, "맨눈", "어두운 하늘에서 맨눈으로 보이는 약 250만 광년 떨어진 은하", True),
    ("m42", "오리온 대성운 (M42)", 5.588, -5.39, "쌍안경", "오리온 허리띠 아래 칼자루 자리의 흐릿한 빛", False),
    ("double_cluster", "페르세우스 이중성단", 2.33, 57.13, "쌍안경", "쌍안경 한 시야에 두 성단이 나란히", False),
    ("m44", "프레세페 성단 (M44)", 8.67, 19.98, "쌍안경", "게자리 가운데 벌집처럼 모인 별", False),
    ("m13", "헤르쿨레스 구상성단 (M13)", 16.695, 36.46, "망원경", "수십만 개 별이 공 모양으로 모인 성단", True),
    ("m57", "고리 성운 (M57)", 18.893, 33.03, "망원경", "거문고자리의 작은 연기 고리", True),
    ("m27", "아령 성운 (M27)", 19.993, 22.72, "망원경", "여우자리의 행성상성운", True),
    ("m8", "석호 성운 (M8)", 18.06, -24.38, "쌍안경", "궁수자리 은하수 속 밝은 성운", True),
    ("m81", "보데 은하 (M81)", 9.926, 69.07, "망원경", "북두칠성 위쪽의 나선은하", True),
    ("milkyway", "은하수 중심 (궁수자리)", 17.76, -28.94, "맨눈", "달 없는 어두운 하늘에서 가장 짙은 은하수", True),
]

# 대표 별자리: key(IAU 약자), 이름, 기준 적경(시), 적위(도), 찾는 법
CONSTELLATIONS = [
    ("Ori", "오리온자리", 5.58, 3.0, "허리띠 세 별이 나란한 겨울 대표 별자리"),
    ("Cas", "카시오페이아자리", 1.0, 60.0, "W 모양 — 북극성을 찾는 길잡이"),
    ("UMa", "북두칠성 (큰곰자리)", 12.0, 55.0, "국자 모양 일곱 별 — 북극성 찾기"),
    ("Cyg", "백조자리", 20.6, 42.0, "은하수 위의 큰 십자가, 여름의 대삼각형"),
    ("Sco", "전갈자리", 16.9, -30.0, "붉은 안타레스가 심장인 S자 별자리"),
    ("Leo", "사자자리", 10.7, 15.0, "물음표를 뒤집은 머리 모양"),
    ("Peg", "페가수스자리", 23.0, 20.0, "가을의 대사각형"),
    ("Gem", "쌍둥이자리", 7.1, 22.0, "카스토르·폴룩스 두 별이 나란히"),
    ("Tau", "황소자리", 4.7, 16.0, "붉은 알데바란과 V자 히아데스 성단"),
    ("Lyr", "거문고자리", 18.8, 36.0, "직녀성 베가가 있는 작은 평행사변형"),
    ("CMa", "큰개자리", 6.8, -22.0, "밤하늘에서 가장 밝은 별 시리우스"),
    ("Sgr", "궁수자리", 19.0, -28.0, "주전자 모양 — 은하수 중심 방향"),
    ("Boo", "목동자리", 14.7, 31.0, "주황빛 아르크투루스가 있는 연 모양"),
    ("Vir", "처녀자리", 13.4, -4.0, "봄의 대곡선 끝 스피카"),
    ("Aur", "마차부자리", 5.5, 42.0, "노란 카펠라가 있는 오각형"),
    ("Aql", "독수리자리", 19.8, 8.0, "견우성 알타이르"),
]

# 밝은 별: ephem 별 이름, 한국어 이름
STARS = [
    ("Sirius", "시리우스"), ("Arcturus", "아르크투루스"), ("Vega", "베가 (직녀성)"), ("Capella", "카펠라"),
    ("Rigel", "리겔"), ("Procyon", "프로키온"), ("Betelgeuse", "베텔게우스"), ("Altair", "알타이르 (견우성)"),
    ("Aldebaran", "알데바란"), ("Antares", "안타레스"), ("Spica", "스피카"), ("Pollux", "폴룩스"),
    ("Fomalhaut", "포말하우트"), ("Deneb", "데네브"), ("Regulus", "레굴루스"),
]

CONST_KO = {
    "Ari": "양자리", "Tau": "황소자리", "Gem": "쌍둥이자리", "Cnc": "게자리", "Leo": "사자자리", "Vir": "처녀자리",
    "Lib": "천칭자리", "Sco": "전갈자리", "Oph": "뱀주인자리", "Sgr": "궁수자리", "Cap": "염소자리", "Aqr": "물병자리",
    "Psc": "물고기자리", "Cet": "고래자리", "Ori": "오리온자리", "CMa": "큰개자리", "CMi": "작은개자리", "Aur": "마차부자리",
    "Boo": "목동자리", "Lyr": "거문고자리", "Aql": "독수리자리", "Cyg": "백조자리", "PsA": "남쪽물고기자리",
    "UMa": "큰곰자리", "Cas": "카시오페이아자리", "Per": "페르세우스자리", "And": "안드로메다자리", "Peg": "페가수스자리",
    "Her": "헤르쿨레스자리", "Sex": "육분의자리", "Crv": "까마귀자리", "Hya": "바다뱀자리",
}

DIRS = ["북", "북동", "동", "남동", "남", "남서", "서", "북서"]
HOW_ORDER = {"맨눈": 0, "쌍안경": 1, "망원경": 2}


class Args(BaseModel):
    lat: float = Field(..., ge=33, le=39, description="위도 (관측지)")
    lon: float = Field(..., ge=124, le=132, description="경도 (관측지)")
    start: str = Field(..., description="관측 시작 (KST, YYYY-MM-DDTHH:MM)")
    end: str = Field(..., description="관측 끝 (KST, YYYY-MM-DDTHH:MM)")
    limit: int = Field(8, ge=1, le=20, description="돌려줄 대상 수")

    @model_validator(mode="after")
    def _window(self):
        try:
            s, e = tl.parse_dt(self.start), tl.parse_dt(self.end)
        except Exception:  # noqa: BLE001
            raise ValueError("start/end 형식")
        if not (timedelta(minutes=10) <= e - s <= timedelta(hours=16)):
            raise ValueError("start~end 는 10분~16시간")
        return self


def _direction(az_rad: float) -> str:
    deg = math.degrees(az_rad) % 360
    return DIRS[int((deg + 22.5) // 45) % 8]


def _fixed(ra_h: float, dec_d: float) -> ephem.FixedBody:
    b = ephem.FixedBody()
    b._ra = ephem.hours(math.radians(ra_h * 15))
    b._dec = ephem.degrees(math.radians(dec_d))
    b._epoch = ephem.J2000
    return b


def _track(obs: ephem.Observer, body, times: list[datetime]) -> list[tuple[datetime, float, float]]:
    out = []
    for t in times:
        obs.date = ephem.Date(t - KST)
        body.compute(obs)
        out.append((t, math.degrees(body.alt), float(body.az)))
    return out


def _summarize(track, min_alt: float) -> dict | None:
    up = [p for p in track if p[1] >= min_alt]
    if not up:
        return None
    best = max(up, key=lambda p: p[1])
    return {"best_at": tl.fmt(best[0]), "alt": round(best[1]), "dir": _direction(best[2]),
            "visible": [tl.fmt(up[0][0]), tl.fmt(up[-1][0])]}


def run(a: Args, stats: CallStats) -> dict:
    s, e = tl.parse_dt(a.start), tl.parse_dt(a.end)
    times, t = [], s
    while t <= e:
        times.append(t)
        t += timedelta(minutes=STEP_MIN)
    if times[-1] != e:
        times.append(e)

    obs = ephem.Observer()
    obs.lat, obs.lon, obs.elevation = str(a.lat), str(a.lon), 0
    obs.pressure = 0   # 대기 굴절 무시 (고도 판단에는 충분)

    moon = ephem.Moon()
    mtrack = _track(obs, moon, times)
    obs.date = ephem.Date(s - KST)
    moon.compute(obs)
    illum = round(moon.moon_phase, 2)
    obs.date = ephem.Date(s - KST + timedelta(hours=12))
    moon.compute(obs)
    waxing = moon.moon_phase > illum
    moon_up = [p for p in mtrack if p[1] > 0]
    bright_moon = bool(moon_up) and illum >= 0.5

    targets: list[dict] = []
    seen_planets: list[tuple[dict, object]] = []
    for cls, key, name, how, note, min_alt in PLANETS:
        body = cls()
        info = _summarize(_track(obs, body, times), min_alt)
        if info:
            obs.date = ephem.Date(tl.parse_dt(info["best_at"]) - KST)
            body.compute(obs)
            abbr = ephem.constellation(body)[0]
            t = {"key": key, "name": name, "kind": "planet", "how": how, "note": note,
                 "constellation": CONST_KO.get(abbr, ephem.constellation(body)[1]), "mag": round(body.mag, 1), **info}
            # 행성끼리 3° 안으로 붙어 있으면 (근접) 함께 보라고 알려 준다
            for other, obody in seen_planets:
                other_body = type(obody)()
                other_body.compute(obs)
                sep = math.degrees(ephem.separation(body, other_body))
                if sep < 3:
                    t["note"] = f"{other['name']}과 {sep:.1f}° 거리로 붙어 보임 (근접) · " + t["note"]
                    other["note"] = f"{name}과 {sep:.1f}° 거리로 붙어 보임 (근접) · " + other["note"]
            seen_planets.append((t, body))
            targets.append(t)

    for key, name, ra, dec, how, note, faint in DEEP_SKY:
        if faint and bright_moon:
            continue        # 밝은 달이 떠 있으면 흐린 성운·은하는 빼고
        info = _summarize(_track(obs, _fixed(ra, dec), times), 25)
        if info:
            targets.append({"key": key, "name": name, "kind": "deep_sky", "how": how, "note": note, **info})

    for key, name, ra, dec, note in CONSTELLATIONS:
        info = _summarize(_track(obs, _fixed(ra, dec), times), 30)
        if info:
            targets.append({"key": key, "name": name, "kind": "constellation", "how": "맨눈", "note": note, **info})

    stars = []
    for en, ko in STARS:
        star = ephem.star(en)
        info = _summarize(_track(obs, star, times), 20)
        if info:
            stars.append({"key": ephem.constellation(star)[0], "star": en, "ra": round(math.degrees(star.a_ra), 3),
                          "dec": round(math.degrees(star.a_dec), 3), "name": ko, "kind": "star", "how": "맨눈", "note": f"{CONST_KO.get(ephem.constellation(star)[0], '')}의 밝은 별".strip(),
                          "mag": round(star.mag, 1), **info})
    stars.sort(key=lambda x: x["mag"])
    targets.extend(stars[:4])

    if moon_up:
        info = _summarize(mtrack, 0)
        targets.append({"key": "moon", "name": "달", "kind": "moon", "how": "맨눈", **info,
                        "note": f"밝기 {round(illum * 100)}% — 쌍안경으로 크레이터" if illum > 0.15 else "가는 초승달·그믐달"})

    if not targets:
        raise ToolError("NO_RESULT", "이 시간대에 충분히 높이 뜨는 대상이 없습니다")

    # 정렬: 행성 → 맨눈 성단·은하 → 별자리 → 쌍안경·망원경 대상 → 밝은 별 → 달. 같은 묶음은 고도 높은 순
    rank = {"planet": 0, "deep_sky": 1, "constellation": 2, "star": 4, "moon": 5}
    def key(x):
        r = rank[x["kind"]]
        if x["kind"] == "deep_sky" and x["how"] != "맨눈":
            r = 3
        return (r, HOW_ORDER.get(x["how"], 3), -x["alt"])
    targets.sort(key=key)
    # 한 종류가 목록을 다 차지하지 않게 종류별 몫을 먼저 채우고, 남는 자리는 순서대로
    quota = {"planet": 3, "deep_sky": 2, "constellation": 2, "star": 1, "moon": 1}
    picked, used = [], {}
    for x in targets:
        if used.get(x["kind"], 0) < quota[x["kind"]]:
            picked.append(x)
            used[x["kind"]] = used.get(x["kind"], 0) + 1
    picked += [x for x in targets if x not in picked]
    chosen = picked[:a.limit]
    chosen.sort(key=key)
    return ok({"window": [a.start, a.end], "moon": {"illumination": illum, "waxing": waxing, "up": bool(moon_up)},
               "targets": chosen, "total": len(targets)},
              source="천체 위치 계산 (PyEphem, 로컬)")


def _alias(name: str) -> list[str]:
    """요청 문장에서 찾을 이름: '플레이아데스 성단 (M45, 좀생이별)' -> 플레이아데스, M45, 좀생이별"""
    base = name.split(" (")[0]
    inner = name[name.find("(") + 1:name.find(")")].split(", ") if "(" in name else []
    first = base.split()[0]
    return list(dict.fromkeys([base, first, *inner]))


def find_requested(message: str) -> list[dict]:
    """사용자가 보고 싶다고 말한 천체 (예: '목성 보러 가고 싶어' -> jupiter). '달빛' 같은 말은 달로 보지 않는다."""
    msg = message or ""
    found = []
    catalog = [(k, n) for _, k, n, *_ in PLANETS] + [(k, n) for k, n, *_ in DEEP_SKY] + [(k, n) for k, n, *_ in CONSTELLATIONS]
    for key, name in catalog:
        # '화성시', '화성에서 출발'처럼 지명으로 쓴 경우는 천체로 보지 않는다
        if any(a and a in msg and f"{a}시" not in msg and f"{a}에서 출발" not in msg for a in _alias(name)):
            found.append({"key": key, "name": name.split(" (")[0]})
    return found[:3]


def bodies_at(lat: float, lon: float, at) -> list[dict]:
    """하늘 지도용: 그 시각 행성·달의 적경·적위(J2000, 도)와 밝기. (화면 표시용, Tool 아님)"""
    obs = ephem.Observer()
    obs.lat, obs.lon, obs.pressure = str(lat), str(lon), 0
    obs.date = ephem.Date(at - KST)
    out = []
    for cls, key, name, *_ in PLANETS + [(ephem.Moon, "moon", "달")]:
        b = cls()
        b.compute(obs)
        out.append({"key": key, "name": name, "ra": round(math.degrees(b.a_ra), 3), "dec": round(math.degrees(b.a_dec), 3),
                    "mag": round(b.mag, 1), **({"illumination": round(b.moon_phase, 2)} if key == "moon" else {})})
    return out


def sky_track(lat: float, lon: float, start, end, step_min: int = 30) -> list[dict]:
    """하늘 시뮬레이터용: start~end 사이 일정 간격으로 해·달·행성의 적경·적위(J2000, 도). 화면이 그 사이를 이어 그린다."""
    obs = ephem.Observer()
    obs.lat, obs.lon, obs.pressure = str(lat), str(lon), 0
    out, t = [], start
    while t <= end:
        obs.date = ephem.Date(t - KST)
        sun, moon = ephem.Sun(obs), ephem.Moon(obs)
        row = {"at": tl.fmt(t), "sun": [round(math.degrees(sun.a_ra), 3), round(math.degrees(sun.a_dec), 3)],
               "moon": [round(math.degrees(moon.a_ra), 3), round(math.degrees(moon.a_dec), 3), round(moon.moon_phase, 3)],
               "planets": {}}
        for cls, key, name, *_ in PLANETS:
            b = cls(obs)
            row["planets"][key] = [round(math.degrees(b.a_ra), 3), round(math.degrees(b.a_dec), 3), round(b.mag, 1)]
        out.append(row)
        t += timedelta(minutes=step_min)
    return out


TOOL = Tool(
    name="get_sky_targets",
    description=(
        "관측지 좌표와 관측 시간대(start~end)에 하늘에서 실제로 볼 수 있는 행성·밝은 별·별자리·성단·성운을 계산한다. "
        "'오늘 밤 뭐 볼 수 있어?', '어떤 별자리가 보여?' 같은 질문, 관측 계획의 볼거리 안내에 쓴다. "
        "가장 높이 뜨는 시각·방향·고도와 맨눈/쌍안경/망원경 구분을 준다."
    ),
    kind="local",
    args_model=Args,
    func=run,
    source="천체 위치 계산 (PyEphem, 로컬)",
    requirement="F3001 확장 · 관측 대상",
    output_desc="targets[]: name, kind(planet/deep_sky/constellation/star/moon), how(맨눈/쌍안경/망원경), best_at, alt, dir, visible[], note; moon{illumination, up}",
)
