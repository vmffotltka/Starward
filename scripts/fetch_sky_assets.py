"""화면용 천체 자료 내려받기 (한 번 실행해 frontend/ 에 저장, 저작자·라이선스는 docs/image_sources.md).

1) 사진: 영어 위키백과 문서의 대표 이미지(위키미디어 공용) 썸네일 — 행성·달·성단·성운·은하
   저작자·라이선스를 위키미디어 메타데이터에서 그대로 가져오고, 자유 라이선스(퍼블릭 도메인·CC)가 아니면 받지 않는다.
2) 별자리 선·별: d3-celestial (Olaf Frohn, BSD-3-Clause) 의 constellations.lines.json / constellations.json / stars.6.json
   → 5등급보다 밝은 별만 남겨 frontend/data/sky_data.json 으로 줄인다.

    python scripts/fetch_sky_assets.py          (pillow 가 있으면 PNG 썸네일을 JPEG 로 줄인다: pip install pillow)
"""
from __future__ import annotations

import html
import io
import json
import re
import time
from pathlib import Path

import requests

try:
    from PIL import Image
except ImportError:      # 없으면 받은 그대로 저장
    Image = None

ROOT = Path(__file__).resolve().parents[1]
IMG_DIR = ROOT / "frontend" / "img" / "sky"
DATA_DIR = ROOT / "frontend" / "data"
UA = {"User-Agent": "Starward/1.0 (SSAFY student project; educational use)"}
WIKI = "https://en.wikipedia.org/w/api.php"
CELESTIAL = "https://cdn.jsdelivr.net/gh/ofrohn/d3-celestial@master/data/"
THUMB = 400

# key -> (영어 위키백과 문서, 한국어 이름)
OBJECTS = {
    "mercury": ("Mercury (planet)", "수성"), "venus": ("Venus", "금성"), "mars": ("Mars", "화성"),
    "jupiter": ("Jupiter", "목성"), "saturn": ("Saturn", "토성"), "uranus": ("Uranus", "천왕성"), "moon": ("Moon", "달"),
    "m45": ("Pleiades", "플레이아데스 성단"), "m31": ("Andromeda Galaxy", "안드로메다 은하"), "m42": ("Orion Nebula", "오리온 대성운"),
    "double_cluster": ("Double Cluster", "페르세우스 이중성단"), "m44": ("Beehive Cluster", "프레세페 성단"),
    "m13": ("Messier 13", "헤르쿨레스 구상성단"), "m57": ("Ring Nebula", "고리 성운"), "m27": ("Dumbbell Nebula", "아령 성운"),
    "m8": ("Lagoon Nebula", "석호 성운"), "m81": ("Messier 81", "보데 은하"), "milkyway": ("Milky Way", "은하수"),
}
FREE = re.compile(r"public domain|^pd|cc[ -]?by|cc0|cc-by-sa|gfdl", re.I)


def strip(s: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def get(url: str, params: dict | None = None, as_json: bool = True):
    """위키미디어는 짧은 시간에 많이 부르면 잠시 막으므로, 실패하면 기다렸다 다시 부른다."""
    for i in range(5):
        r = requests.get(url, params=params, headers=UA, timeout=60)
        if r.ok:
            try:
                return r.json() if as_json else r.content
            except ValueError:
                pass
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"요청 실패: {url} ({r.status_code})")


def save_image(key: str, data: bytes) -> str:
    """가능하면 JPEG(품질 82)로 다시 저장해 용량을 줄인다. 투명 배경은 밤하늘 색으로 채운다."""
    if Image is None:
        ext = ".png" if data[:4] == b"\x89PNG" else ".jpg"
        (IMG_DIR / f"{key}{ext}").write_bytes(data)
        return ext
    im = Image.open(io.BytesIO(data))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (8, 13, 34))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    im.convert("RGB").save(IMG_DIR / f"{key}.jpg", "JPEG", quality=82, optimize=True, progressive=True)
    return ".jpg"


def fetch_images() -> dict:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    titles = "|".join(t for t, _ in OBJECTS.values())
    for old in IMG_DIR.glob("*"):
        old.unlink()
    r = get(WIKI, {"action": "query", "prop": "pageimages", "piprop": "thumbnail|name", "pithumbsize": THUMB,
                   "titles": titles, "redirects": 1, "format": "json"})
    by_title = {p["title"]: p for p in r["query"]["pages"].values()}
    for red in r["query"].get("redirects", []) + r["query"].get("normalized", []):
        if red["to"] in by_title:
            by_title[red["from"]] = by_title[red["to"]]
    out = {}
    for key, (title, ko) in OBJECTS.items():
        page = by_title.get(title)
        if not page or "thumbnail" not in page:
            print(f"  - {key}: 대표 이미지 없음")
            continue
        fname = page["pageimage"]
        time.sleep(1)
        meta = get(WIKI, {"action": "query", "titles": f"File:{fname}", "prop": "imageinfo",
                          "iiprop": "extmetadata|url", "format": "json"})
        info = next(iter(meta["query"]["pages"].values()))["imageinfo"][0]
        em = info.get("extmetadata", {})
        lic = strip(em.get("LicenseShortName", {}).get("value"))
        if not FREE.search(lic):
            print(f"  - {key}: 자유 라이선스가 아니라 건너뜀 ({lic})")
            continue
        ext = save_image(key, get(page["thumbnail"]["source"], as_json=False))
        out[key] = {"file": f"img/sky/{key}{ext}", "name": ko, "title": fname.replace("_", " "),
                    "artist": strip(em.get("Artist", {}).get("value"))[:120] or "Wikimedia Commons",
                    "license": lic, "source": info.get("descriptionurl")}
        print(f"  + {key:<15} {lic:<22} {out[key]['artist'][:50]}")
    return out


def fetch_sky() -> dict:
    lines = get(CELESTIAL + "constellations.lines.json")["features"]
    names = {f["id"]: f for f in get(CELESTIAL + "constellations.json")["features"]}
    stars = get(CELESTIAL + "stars.6.json")["features"]
    ra = lambda lon: round(lon + 360 if lon < 0 else lon, 3)      # d3-celestial 경도(-180~180) -> 적경(0~360도)
    cons = {}
    for f in lines:
        n = names.get(f["id"], {}).get("properties", {})
        c = names.get(f["id"], {}).get("geometry", {}).get("coordinates", [0, 0])
        cons[f["id"]] = {"ko": n.get("ko") or n.get("name"), "en": n.get("name"), "rank": int(n.get("rank", 3)),
                         "center": [ra(c[0]), round(c[1], 3)],
                         "lines": [[[ra(p[0]), round(p[1], 3)] for p in seg] for seg in f["geometry"]["coordinates"]]}
    # 6등급(맨눈 한계)까지 — 하늘 시뮬레이터가 하늘 밝기에 따라 보이는 별만 고른다
    bright = [[ra(s["geometry"]["coordinates"][0]), round(s["geometry"]["coordinates"][1], 2), round(s["properties"]["mag"], 2),
               round(float(s["properties"].get("bv") or 0.6), 2)]
              for s in stars if s["properties"]["mag"] <= 6.0]
    bright.sort(key=lambda s: s[2])
    # 은하수 윤곽: ol1(가장 옅은 바깥) ~ ol5(가장 짙은 안쪽) 다각형. 점 수를 줄여 가볍게
    mw = get(CELESTIAL + "mw.json")["features"]
    milky = []
    for f in mw:
        polys = f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]
        for poly in polys:
            # 고리 여러 개 = 바깥 윤곽 + 안쪽 암흑대(구멍). 화면에서 even-odd 로 칠해 암흑대가 비게 한다
            rings = [[[ra(p[0]), round(p[1], 2)] for p in ring[::2 if len(ring) > 120 else 1]] for ring in poly if len(ring) >= 4]
            milky.append({"level": int(str(f["id"])[-1]) if str(f["id"])[-1].isdigit() else 1, "rings": rings})
    print(f"  별자리 {len(cons)}개, 별 {len(bright)}개 (6등급 이하), 은하수 {len(milky)}단계 · 고리 {sum(len(m['rings']) for m in milky)}개")
    return {"constellations": cons, "stars": bright, "milky_way": milky,
            "source": "d3-celestial (Olaf Frohn), BSD-3-Clause — https://github.com/ofrohn/d3-celestial"}


# 설명: 한국어 위키백과 요약 (CC BY-SA 4.0, 문서 링크와 함께 표시). key -> 찾아볼 문서 제목 후보
INFO_TITLES = {
    "mercury": ["수성"], "venus": ["금성"], "mars": ["화성"], "jupiter": ["목성"], "saturn": ["토성"], "uranus": ["천왕성"], "moon": ["달"],
    "m45": ["플레이아데스 성단", "플레이아데스"], "m31": ["안드로메다 은하", "안드로메다은하"], "m42": ["오리온 대성운", "오리온 성운"],
    "double_cluster": ["페르세우스자리 이중성단", "이중성단"], "m44": ["벌집 성단", "프레세페 성단", "M44"],
    "m13": ["헤르쿨레스자리 구상성단", "M13 (천체)", "메시에 13"], "m57": ["고리 성운"], "m27": ["아령 성운"], "m8": ["석호 성운"],
    "m81": ["보데 은하", "M81"], "milkyway": ["우리은하", "은하수"],
    "Ori": ["오리온자리"], "Cas": ["카시오페이아자리"], "UMa": ["큰곰자리"], "Cyg": ["백조자리"], "Sco": ["전갈자리"], "Leo": ["사자자리"],
    "Peg": ["페가수스자리"], "Gem": ["쌍둥이자리"], "Tau": ["황소자리"], "Lyr": ["거문고자리"], "CMa": ["큰개자리"], "Sgr": ["궁수자리"],
    "Boo": ["목동자리"], "Vir": ["처녀자리"], "Aur": ["마차부자리"], "Aql": ["독수리자리"],
    "star:Sirius": ["시리우스"], "star:Arcturus": ["아르크투루스"], "star:Vega": ["베가 (항성)", "직녀성"], "star:Capella": ["카펠라"],
    "star:Rigel": ["리겔"], "star:Procyon": ["프로키온"], "star:Betelgeuse": ["베텔게우스"], "star:Altair": ["알타이르", "견우성"],
    "star:Aldebaran": ["알데바란"], "star:Antares": ["안타레스"], "star:Spica": ["스피카"], "star:Pollux": ["폴룩스 (항성)", "폴룩스"],
    "star:Fomalhaut": ["포말하우트"], "star:Deneb": ["데네브"], "star:Regulus": ["레굴루스"],
}
KO_SUMMARY = "https://ko.wikipedia.org/api/rest_v1/page/summary/"


def fetch_info() -> dict:
    path = DATA_DIR / "sky_info.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}     # 이미 받은 건 다시 받지 않는다
    for key, titles in INFO_TITLES.items():
        if key in out:
            print(f"  = {key:<16} {out[key]['title']}")
            continue
        for t in titles:
            for wait in (0, 5, 15, 30):           # 너무 빨리 부르면 429 -> 기다렸다 다시
                time.sleep(wait or 1.0)
                r = requests.get(KO_SUMMARY + requests.utils.quote(t.replace(" ", "_")), headers=UA, timeout=30)
                if r.status_code != 429 and r.status_code < 500:
                    break
            if r.status_code != 200:
                continue
            d = r.json()
            if d.get("type") == "disambiguation" or not d.get("extract"):
                continue
            out[key] = {"title": d.get("title"), "extract": d["extract"].strip()[:700],
                        "url": d.get("content_urls", {}).get("desktop", {}).get("page")}
            break
        print(f"  {'+' if key in out else '-'} {key:<16} {out.get(key, {}).get('title', '(없음)')}")
    return out


def write_doc(images: dict) -> None:
    rows = "\n".join(f"| {v['name']} | [{v['title']}]({v['source']}) | {v['artist']} | {v['license']} |" for v in images.values())
    (ROOT / "docs" / "image_sources.md").write_text(f"""# 천체 사진·별자리 자료 출처

`scripts/fetch_sky_assets.py` 가 받아 `frontend/img/sky/`, `frontend/data/` 에 저장한다. 화면에서는 썸네일(가로 {THUMB}px)만 쓴다.
저작자·라이선스는 위키미디어 공용 메타데이터에서 그대로 가져왔고, 자유 라이선스가 아닌 이미지는 받지 않는다.

## 사진 (위키미디어 공용 — 영어 위키백과 문서 대표 이미지)

| 대상 | 파일 | 저작자 | 라이선스 |
|---|---|---|---|
{rows}

## 별자리 선·별 위치

- [d3-celestial](https://github.com/ofrohn/d3-celestial) (Olaf Frohn) — BSD-3-Clause. 별자리 선(`constellations.lines.json`),
  별자리 이름(한국어 포함, `constellations.json`), 별 목록(`stars.6.json`, 5등급보다 밝은 별만 사용).
- 별자리 그림과 하늘 지도는 이 좌표로 화면에서 직접 그린다 (사진 아님).
""", encoding="utf-8")


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    import sys
    if "faint" in sys.argv[1:] or "sky" in sys.argv[1:]:
        # 하늘 시뮬레이터 배경용: 6~8등급 별 (맨눈 한계보다 어두운 별 — 은하수 알갱이·사진 모드). 시뮬레이터만 불러온다
        stars = get(CELESTIAL + "stars.8.json")["features"]
        ra = lambda lon: round(lon + 360 if lon < 0 else lon, 2)
        faint = [[ra(s["geometry"]["coordinates"][0]), round(s["geometry"]["coordinates"][1], 2), round(s["properties"]["mag"], 1)]
                 for s in stars if 6.0 < s["properties"]["mag"] <= 8.0]
        (DATA_DIR / "sky_faint.json").write_text(json.dumps(faint, separators=(",", ":")), encoding="utf-8")
        print(f"  6~8등급 별 {len(faint)}개 -> sky_faint.json")
        if "faint" in sys.argv[1:]:
            return
    if "sky" in sys.argv[1:]:           # 별·별자리·은하수만 다시 받기
        print("별자리·별·은하수")
        (DATA_DIR / "sky_data.json").write_text(json.dumps(fetch_sky(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return
    if "info" in sys.argv[1:]:          # 설명만 다시 받기
        print("설명 (한국어 위키백과)")
        (DATA_DIR / "sky_info.json").write_text(json.dumps(fetch_info(), ensure_ascii=False, indent=1), encoding="utf-8")
        return
    print("설명 (한국어 위키백과)")
    (DATA_DIR / "sky_info.json").write_text(json.dumps(fetch_info(), ensure_ascii=False, indent=1), encoding="utf-8")
    print("사진")
    images = fetch_images()
    (DATA_DIR / "sky_images.json").write_text(json.dumps(images, ensure_ascii=False, indent=1), encoding="utf-8")
    print("별자리·별")
    (DATA_DIR / "sky_data.json").write_text(json.dumps(fetch_sky(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    write_doc(images)
    print("완료 -> frontend/img/sky, frontend/data, docs/image_sources.md")


if __name__ == "__main__":
    main()
