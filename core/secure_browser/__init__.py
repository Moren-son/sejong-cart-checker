"""
secure_browser — 로그인 세션을 다루는 '보안 경계' 패키지

이 패키지만 브라우저 프로필(쿠키)·디버깅 통로·허용 사이트를 다룬다.
나머지 코드(app, gmarket, matcher…)는 아래 공개 API만 사용할 것.
보안 설계와 남은 과제: SECURITY.md
"""
from . import bridge
from .bridge import ExtSession
from .cdp import CDP, BrowserError, NotAllowed, connect_page, is_alive, list_pages
from .launcher import BrowserSession, attach_existing, clear_login_data, close, find_browsers, launch, save_login
from .paths import APP_DIR, LOG_DIR
from .policy import SecurityPolicy

__all__ = ["bridge", "ExtSession", "CDP", "BrowserError", "NotAllowed", "connect_page", "is_alive", "list_pages",
           "BrowserSession", "attach_existing", "clear_login_data", "close", "find_browsers", "launch", "save_login",
           "APP_DIR", "LOG_DIR", "SecurityPolicy"]
