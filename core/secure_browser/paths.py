"""저장 위치 — 이 패키지 밖에서는 경로를 직접 만들지 말 것"""
import os
from pathlib import Path

APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "CartChecker"
PROFILE_ROOT = APP_DIR / "profiles"          # 브라우저 프로필(로그인 쿠키) — 민감
PERSIST_PROFILE = PROFILE_ROOT / "default"   # '로그인 유지' 모드
EPHEMERAL_PREFIX = "tmp-"                   # '로그인 유지 안 함' 모드(종료 시 삭제)
LEGACY_PROFILE = APP_DIR / "profile"         # v2.0 위치 → 자동 이전
STATE_FILE = APP_DIR / "browser_state.json"  # 실행 중 세션(포트·PID) — 쿠키 없음
POLICY_FILE = APP_DIR / "policy.json"
LOGIN_FILE = APP_DIR / "login.dat"           # 지마켓 로그인 쿠키(DPAPI 암호화, 이 윈도우 계정만) — 민감
LOG_DIR = APP_DIR / "logs"                   # 진단 파일(개인정보 제거본)만
