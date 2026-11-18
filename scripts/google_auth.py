"""Google Calendar 계정 연결 (최초 1회). F3023 Google 구현체용.

준비: Google Cloud Console > API 및 서비스 > Google Calendar API 사용 설정
      > 사용자 인증 정보 > OAuth 클라이언트 ID(데스크톱 앱) 생성 > JSON 다운로드 -> data/google_credentials.json
실행: python scripts/google_auth.py   (브라우저가 열리면 계정 선택·허용)
결과: data/google_token.json 생성 -> .env 에 CALENDAR_PROVIDER=google
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: E402

from app.calendar_sync.providers import GoogleCalendar  # noqa: E402

cred = Path(os.getenv("GOOGLE_CREDENTIALS") or ROOT / "data" / "google_credentials.json")
if not cred.exists():
    sys.exit(f"OAuth 클라이언트 파일이 없습니다: {cred}")
flow = InstalledAppFlow.from_client_secrets_file(str(cred), GoogleCalendar.SCOPES)
creds = flow.run_local_server(port=0)
tp = GoogleCalendar.token_path()
tp.parent.mkdir(parents=True, exist_ok=True)
tp.write_text(creds.to_json(), encoding="utf-8")
print(f"연결 완료: {tp}  (.env 에 CALENDAR_PROVIDER=google 설정)")
