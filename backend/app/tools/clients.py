"""외부 API HTTP 클라이언트. 오류는 모두 ToolError(실패 코드) 로 바꾼다.

오류 메시지에는 API 키나 원본 응답을 넣지 않는다 (NF3002).
"""
from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET

import requests

from .. import config  # noqa: F401 - Tool 만 단독으로 불러도 .env 를 읽도록
from .base import ToolError

TIMEOUT = 10

_AUTH_MSGS = ("SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED", "UNREGISTERED_IP", "DEADLINE_HAS_EXPIRED")
_RESULT_CODE_MAP = {
    "10": "INVALID_INPUT", "11": "INVALID_INPUT",
    "20": "AUTH_ERROR", "30": "AUTH_ERROR", "31": "AUTH_ERROR", "32": "AUTH_ERROR",
    "22": "RATE_LIMIT",
}


def _get(url: str, params: dict, headers: dict | None = None) -> requests.Response:
    try:
        return requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
    except requests.Timeout:
        raise ToolError("NETWORK_ERROR", "외부 API 응답 시간 초과")
    except requests.RequestException as e:
        raise ToolError("NETWORK_ERROR", f"외부 API 연결 실패 ({type(e).__name__})")


def data_go_kr_get(url: str, params: dict) -> list[dict]:
    """공공데이터포털 호출 -> item 목록. 결과 0건이면 빈 목록 (판단은 호출한 Tool 이 한다)."""
    key = os.getenv("DATA_GO_KR_KEY")
    if not key:
        raise ToolError("NO_API_KEY", "공공데이터포털 API 키가 설정되지 않았습니다")
    r = _get(url, {"serviceKey": key, **params})
    if r.status_code != 200:
        raise ToolError("API_ERROR", f"공공데이터포털 HTTP {r.status_code}")
    text = r.text.strip()
    try:
        if text.startswith("{"):
            resp = json.loads(text).get("response", {})
            code = str(resp.get("header", {}).get("resultCode", ""))
            msg = resp.get("header", {}).get("resultMsg", "")
            items = resp.get("body", {}).get("items")
            item = items.get("item", []) if isinstance(items, dict) else []
            if isinstance(item, dict):
                item = [item]
        else:
            root = ET.fromstring(text)
            auth = root.findtext(".//returnAuthMsg")
            if auth:
                if "LIMITED_NUMBER" in auth:
                    raise ToolError("RATE_LIMIT", "공공데이터포털 호출 한도를 초과했습니다")
                if any(k in auth for k in _AUTH_MSGS):
                    raise ToolError("AUTH_ERROR", "공공데이터포털 API 키 인증에 실패했습니다 (승인 직후라면 잠시 후 다시 시도)")
                raise ToolError("API_ERROR", "공공데이터포털 게이트웨이 오류")
            code = (root.findtext(".//resultCode") or "").strip()
            msg = (root.findtext(".//resultMsg") or "").strip()
            item = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    except (ValueError, ET.ParseError):
        raise ToolError("API_ERROR", "공공데이터포털 응답을 해석할 수 없습니다")

    if code == "03":           # NODATA_ERROR
        return []
    if code not in ("00", "0", "0000"):
        mapped = _RESULT_CODE_MAP.get(code, "API_ERROR")
        raise ToolError(mapped, f"공공데이터포털 오류 ({code} {msg})".strip())
    return item


def kakao_get(url: str, params: dict) -> dict:
    key = os.getenv("KAKAO_REST_API_KEY")
    if not key:
        raise ToolError("NO_API_KEY", "카카오 REST API 키가 설정되지 않았습니다")
    r = _get(url, params, headers={"Authorization": f"KakaoAK {key}"})
    if r.status_code == 401:
        raise ToolError("AUTH_ERROR", "카카오 API 키 인증에 실패했습니다")
    if r.status_code == 403:
        raise ToolError("AUTH_ERROR", "카카오 API 사용 권한이 없습니다 (콘솔에서 카카오맵 사용 설정 확인)")
    if r.status_code == 429:
        raise ToolError("RATE_LIMIT", "카카오 API 호출 한도를 초과했습니다")
    if r.status_code == 400:
        raise ToolError("INVALID_INPUT", "카카오 API 입력값 오류")
    if r.status_code != 200:
        raise ToolError("API_ERROR", f"카카오 API HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError:
        raise ToolError("API_ERROR", "카카오 API 응답을 해석할 수 없습니다")
