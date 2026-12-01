"""
보안 정책 — 바꿀 수 있는 보안 설정은 모두 여기 한 곳에.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field

from .paths import APP_DIR, POLICY_FILE


@dataclass
class SecurityPolicy:
    # 로그인 유지: True = 전용 프로필에 쿠키 보관(개인 PC), False = 실행마다 새 프로필, 종료 시 삭제(공용 PC)
    keep_login: bool = True
    # 이 기간이 지나면 보관된 로그인 정보를 자동 삭제(일). 0 = 사용 안 함
    max_login_age_days: int = 30
    # 프로그램 종료 시 전용 브라우저도 닫기(제어 통로 닫힘)
    close_browser_on_exit: bool = True
    # 이미 디버그 모드로 떠 있는 크롬(예: 예전 실행.bat 의 --remote-debugging-port=9222)이 있으면 새로 띄우지 않고 붙음.
    # 그 크롬은 이 프로그램이 닫지 않는다. [] 로 두면 기능 끔
    attach_ports: list[int] = field(default_factory=lambda: [9222])
    # 프로그램이 붙거나 스크립트를 실행할 수 있는 사이트(호스트 끝부분 일치)
    allowed_hosts: list[str] = field(default_factory=lambda: ["gmarket.co.kr", "11st.co.kr"])

    @staticmethod
    def load() -> "SecurityPolicy":
        p = SecurityPolicy()
        try:
            d = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
            for k, v in d.items():
                if hasattr(p, k) and k != "allowed_hosts":   # 허용 사이트는 파일로 넓힐 수 없음
                    setattr(p, k, v)
        except Exception:
            pass
        extra = os.environ.get("CARTCHECKER_TEST_HOSTS")    # 자동 테스트 전용
        if extra:
            p.allowed_hosts = p.allowed_hosts + extra.split(",")
        return p

    def save(self):
        APP_DIR.mkdir(parents=True, exist_ok=True)
        d = asdict(self); d.pop("allowed_hosts", None)
        POLICY_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    def host_allowed(self, url: str) -> bool:
        from urllib.parse import urlparse
        h = (urlparse(url).hostname or "").lower()
        return any(h == a or h.endswith("." + a) for a in self.allowed_hosts)
