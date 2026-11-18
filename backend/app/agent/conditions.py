"""요청 조건 (F3005). 기준 · 선호 · 제약으로 나누고, 말하지 않은 값은 비워 둔다."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

GOALS = ("milky_way", "meteor", "stars", "moon_ok")

FIELD_GROUPS = {
    "기준": ["nights", "origin"],
    "선호": ["site_name", "region", "goal", "max_km"],
    "제약": ["depart_after", "return_by", "stay_until", "min_observe_min"],
}
FIELDS = [f for fs in FIELD_GROUPS.values() for f in fs] + ["nights_text"]

FIELD_LABEL = {
    "nights": "밤 날짜", "nights_text": "날짜 표현", "origin": "출발지", "site_name": "관측지", "region": "지역",
    "goal": "관측 목표", "max_km": "최대 거리(km)", "depart_after": "출발 가능 시각", "return_by": "귀가 시각",
    "stay_until": "관측지 체류 한계", "min_observe_min": "최소 관측 시간(분)",
}

_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _date_ok(s: Any) -> bool:
    try:
        datetime.strptime(str(s), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def sanitize(changes: dict) -> tuple[dict, list[str]]:
    """LLM 이 뽑은 값의 형식을 규칙으로 검사한다. 형식이 틀린 값은 버리고 경고로 남긴다."""
    out, warnings = {}, []
    for k, v in (changes or {}).items():
        if k not in FIELDS or v in (None, "", []):
            continue
        if k == "nights":
            vals = v if isinstance(v, list) else [v]
            good = sorted({str(x) for x in vals if _date_ok(x)})
            if len(good) != len(vals):
                warnings.append(f"해석할 수 없는 날짜 제외: {[x for x in vals if not _date_ok(x)]}")
            if good:
                out[k] = good[:7]
        elif k in ("depart_after", "return_by", "stay_until"):
            m = _HHMM.match(str(v).strip())
            if m:
                out[k] = f"{int(m.group(1)):02d}:{m.group(2)}"
            else:
                warnings.append(f"{FIELD_LABEL[k]} 형식 오류: {v}")
        elif k == "goal":
            if v in GOALS:
                out[k] = v
            else:
                warnings.append(f"알 수 없는 관측 목표: {v}")
        elif k in ("max_km", "min_observe_min"):
            try:
                num = float(v)
                if num > 0:
                    out[k] = int(num) if k == "min_observe_min" else num
            except (TypeError, ValueError):
                warnings.append(f"{FIELD_LABEL[k]} 숫자 아님: {v}")
        else:
            out[k] = str(v).strip()
    return out, warnings


def merge(prev: dict, changes: dict, clear: list[str], reset: bool) -> dict:
    """바뀐 조건만 갱신한다 (F3010). reset 이면 이전 조건을 버린다."""
    cond = {} if reset else dict(prev or {})
    for k in clear or []:
        cond.pop(k, None)
    cond.update(changes)
    if "nights" in changes and "nights_text" not in changes:
        cond.pop("nights_text", None)
    return cond


def grouped(cond: dict) -> dict:
    return {g: {f: cond[f] for f in fs if cond.get(f) not in (None, [], "")} for g, fs in FIELD_GROUPS.items()}
