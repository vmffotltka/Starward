"""실행 설정. 값은 모두 환경변수(.env)에서 읽는다 (NF3001)."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    """KST 기준 현재 시각 (tz 정보 없는 datetime 으로 통일)."""
    return datetime.now(KST).replace(tzinfo=None)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default) or default


# 키 이름 목록 — 값은 절대 화면/로그에 내보내지 않는다 (NF3002)
API_KEY_NAMES = {
    "DATA_GO_KR_KEY": "공공데이터포털 (천문연·기상청)",
    "KAKAO_REST_API_KEY": "카카오 (로컬·모빌리티)",
    "GMS_KEY": "SSAFY GMS (LLM)",
}


def key_status() -> dict[str, bool]:
    return {name: bool(os.getenv(name)) for name in API_KEY_NAMES}
