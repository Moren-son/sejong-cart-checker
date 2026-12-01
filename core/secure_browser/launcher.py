"""
설치된 크롬/엣지/웨일을 '대조 전용 프로필'로 실행·종료
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import websocket

from . import login_store, profile
from .cdp import BrowserError, http_json, is_alive, open_tab
from .paths import APP_DIR, LOGIN_FILE, STATE_FILE
from .policy import SecurityPolicy


def _candidates() -> list[tuple[str, list[str]]]:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    lad = os.environ.get("LOCALAPPDATA", "")
    return [
        ("크롬", [rf"{pf}\Google\Chrome\Application\chrome.exe", rf"{pf86}\Google\Chrome\Application\chrome.exe",
                 rf"{lad}\Google\Chrome\Application\chrome.exe"]),
        ("엣지", [rf"{pf86}\Microsoft\Edge\Application\msedge.exe", rf"{pf}\Microsoft\Edge\Application\msedge.exe"]),
        ("웨일", [rf"{pf}\Naver\Naver Whale\Application\whale.exe", rf"{pf86}\Naver\Naver Whale\Application\whale.exe",
                 rf"{lad}\Naver\Naver Whale\Application\whale.exe"]),
    ]


def find_browsers() -> dict[str, str]:
    found: dict[str, str] = {}
    for label, paths in _candidates():
        for p in paths:
            if p and Path(p).is_file():
                found[label] = p
                break
    env = os.environ.get("CARTCHECKER_BROWSER")     # 자동 테스트 전용
    if env and Path(env).is_file():
        found = {"지정 브라우저": env, **found}
    return found


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class BrowserSession:
    port: int
    pid: int | None
    label: str
    profile: str = ""
    ephemeral: bool = False
    external: bool = False   # 이 프로그램이 띄운 게 아닌, 이미 열려 있던 크롬(닫지 않음)

    def save(self):
        APP_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(asdict(self), ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def load() -> "BrowserSession | None":
        try:
            s = BrowserSession(**json.loads(STATE_FILE.read_text(encoding="utf-8")))
            return s if is_alive(s.port) else None
        except Exception:
            return None


def launch(label: str, exe: str, start_url: str, headless: bool = False,
           policy: SecurityPolicy | None = None) -> BrowserSession:
    policy = policy or SecurityPolicy.load()
    existing = BrowserSession.load() or attach_existing(policy)
    if existing:
        use_tab(existing.port, start_url, policy)
        return existing
    profile.cleanup_stale()
    prof, eph = profile.new_profile(policy.keep_login, policy.max_login_age_days)
    port = _free_port()
    args = [exe, f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate", "--disable-sync"]
    if headless:
        args += ["--headless=new", "--no-sandbox"]
    carry = (not eph) and policy.keep_login and LOGIN_FILE.exists()
    args.append("about:blank" if carry else start_url)      # 저장된 로그인을 먼저 넣고 페이지를 연다
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008 if sys.platform == "win32" else 0
    proc = subprocess.Popen(args, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if is_alive(port):
            s = BrowserSession(port=port, pid=proc.pid, label=label, profile=str(prof), ephemeral=eph)
            s.save()
            if carry:
                try:
                    login_store.restore(port, policy)
                except Exception:
                    pass                                         # 복원 실패 → 그냥 로그인하면 됨
                _navigate_blank(port, start_url, policy)
            return s
        if proc.poll() is not None and not is_alive(port):
            break
        time.sleep(0.25)
    if eph:
        profile.wipe(prof)
    raise BrowserError(f"{label}를 열지 못했어요. 같은 전용 프로필 창이 남아 있으면 모두 닫고 다시 시도해 주세요.")


def attach_existing(policy: SecurityPolicy | None = None) -> BrowserSession | None:
    """이미 디버그 모드로 떠 있는 크롬(127.0.0.1:attach_ports)에 붙기. 새 창을 띄우지 않고 탭만 추가해서 쓴다."""
    policy = policy or SecurityPolicy.load()
    for port in policy.attach_ports or []:
        try:
            ver = http_json(int(port), "/json/version", timeout=1.0)
        except Exception:
            continue
        name = (ver.get("Browser") or "크롬").split("/")[0]
        s = BrowserSession(port=int(port), pid=None, label=f"열려 있던 {name}", external=True)
        s.save()
        return s
    return None


def use_tab(port: int, url: str, policy: SecurityPolicy | None = None):
    """같은 사이트 탭이 이미 있으면 그 탭을 앞으로, 없으면 탭 하나만 추가"""
    from urllib.parse import urlparse
    from .cdp import activate, list_pages
    host = urlparse(url).hostname or ""
    t = next((p for p in list_pages(port) if host and host in p.get("url", "")), None) if url != "about:blank" else None
    if t:
        activate(port, t["id"])
    else:
        open_tab(port, url, policy)


def _navigate_blank(port: int, url: str, policy: SecurityPolicy):
    """처음 뜬 빈 탭을 url 로 이동(허용 사이트만)"""
    if url == "about:blank":
        return
    from .cdp import list_pages
    try:
        t = next((p for p in list_pages(port) if p.get("url", "").startswith("about:blank")), None)
        if t is None or not policy.host_allowed(url):
            use_tab(port, url, policy); return
        ws = websocket.create_connection(t["webSocketDebuggerUrl"], timeout=5, suppress_origin=True)
        ws.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": url}}))
        ws.recv(); ws.close()
    except Exception:
        try:
            use_tab(port, url, policy)
        except Exception:
            pass


def save_login(session: BrowserSession | None) -> int:
    """전용 브라우저의 지마켓 로그인을 저장(다음에 새로 띄울 때 복원). 사용자가 연 크롬·공용 PC 모드는 저장 안 함"""
    if not session or session.external or session.ephemeral or not is_alive(session.port):
        return 0
    try:
        return login_store.save(session.port)
    except Exception:
        return 0


def close(session: BrowserSession | None):
    if session and session.external:
        # 사용자가 연 크롬은 닫지 않는다(연결 정보만 지움)
        STATE_FILE.unlink(missing_ok=True)
        return
    if session and is_alive(session.port):
        save_login(session)                                     # 닫기 전에 최신 로그인 저장
        try:
            ver = http_json(session.port, "/json/version")
            ws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=5, suppress_origin=True)
            ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
            ws.close()
        except Exception:
            pass
        for _ in range(20):
            if not is_alive(session.port):
                break
            time.sleep(0.25)
    if session and session.ephemeral and session.profile:
        # 크롬 보조 프로세스(crashpad 등)가 포트가 닫힌 뒤에도 프로필 파일을 잡고 있어 삭제가 실패할 수 있다.
        # → 본 프로세스 종료를 기다리고, 이 프로필을 쓰는 남은 프로세스를 끝낸 뒤 지운다.
        _wait_exit(session.pid, 10.0)
        _kill_profile_procs(session.profile)
        profile.wipe(Path(session.profile), retries=30)
    STATE_FILE.unlink(missing_ok=True)


def _wait_exit(pid: int | None, timeout: float):
    if not pid or sys.platform != "win32":
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, int(pid))   # SYNCHRONIZE
    if h:
        k32.WaitForSingleObject(h, int(timeout * 1000))
        k32.CloseHandle(h)


def _kill_profile_procs(prof: str):
    """--user-data-dir 가 이 임시 프로필인 프로세스만 종료(다른 브라우저 창은 건드리지 않음)"""
    if sys.platform != "win32" or not prof:
        return
    p = str(Path(prof).resolve()).replace("'", "''")
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains('" + p + "') } "
          "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=20,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception:
        pass


def clear_login_data():
    s = BrowserSession.load()
    login_store.forget()
    if s and not s.external and is_alive(s.port):
        s.ephemeral = True                                      # 닫을 때 다시 저장하지 않게
        s.profile = ""
    close(s)
    login_store.forget()
    time.sleep(1.0)
    profile.wipe_all()
