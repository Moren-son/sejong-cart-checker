"""
login_store.py — 지마켓 로그인을 브라우저를 닫았다 켜도 유지

지마켓 PC 로그인 쿠키(lat, lrt, sca, user_info …)는 '세션 쿠키'라 브라우저를 닫으면 사라지고,
로그인 화면에 '로그인 상태 유지'도 없다(2026-11 확인). 그래서
  · 저장: 전용 브라우저의 허용 사이트(지마켓·11번가) 쿠키만 골라 윈도우 DPAPI(현재 윈도우 계정)로 암호화해 login.dat 에 저장
          — 대조·체크가 끝날 때, 프로그램이 전용 브라우저를 닫을 때
  · 복원: 프로그램이 전용 브라우저를 새로 띄울 때, 페이지를 열기 전에 쿠키를 되돌려 넣음
지키는 것
  · '로그인 상태 유지 (개인 PC)'가 꺼져 있으면(공용 PC) 저장하지 않고, 있던 파일도 지움
  · 보관 기간(max_login_age_days, 기본 30일) 규칙은 전용 프로필과 같이 적용(프로필이 만료되면 함께 삭제)
  · [로그인 정보 지우기]로 함께 삭제
  · 사용자가 따로 연 크롬(external)이나 평소 브라우저의 쿠키는 읽지 않음
  · 같은 윈도우 계정으로 로그인한 사람만 풀 수 있음(다른 계정·다른 PC로 파일을 복사해도 못 씀)
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import time
from ctypes import wintypes

import websocket

from .cdp import http_json
from .paths import LOGIN_FILE
from .policy import SecurityPolicy

_ENTROPY = b"CartChecker-login-v1"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(b: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(b, len(b))
    return _Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _dpapi(data: bytes, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise OSError("윈도우에서만 지원")
    c32 = ctypes.windll.crypt32
    src, ent, out = _blob(data), _blob(_ENTROPY), _Blob()
    fn = c32.CryptProtectData if protect else c32.CryptUnprotectData
    args = (ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out)) if protect else \
           (ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))
    if not fn(*args):
        raise OSError("DPAPI 실패")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _browser_call(port: int, method: str, params: dict | None = None):
    """브라우저 전체(탭이 아닌) CDP 호출 — 페이지를 열지 않고 쿠키를 읽고 씀"""
    ver = http_json(port, "/json/version")
    ws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
    try:
        ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        end = time.time() + 10
        while time.time() < end:
            m = json.loads(ws.recv())
            if m.get("id") == 1:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message", "CDP 오류"))
                return m.get("result", {})
    finally:
        ws.close()
    raise TimeoutError(method)


def _allowed(c: dict, policy: SecurityPolicy) -> bool:
    return policy.host_allowed("https://" + c.get("domain", "").lstrip(".") + "/")


_KEEP = ("name", "value", "domain", "path", "secure", "httpOnly", "sameSite", "expires", "priority")


def save(port: int, policy: SecurityPolicy | None = None) -> int:
    """전용 브라우저의 허용 사이트 쿠키를 암호화해 저장. 저장한 쿠키 수(0 = 저장 안 함)"""
    policy = policy or SecurityPolicy.load()
    if not policy.keep_login:
        forget()
        return 0
    cookies = [c for c in _browser_call(port, "Storage.getCookies").get("cookies", []) if _allowed(c, policy)]
    if not cookies:
        return 0
    keep = [{k: c[k] for k in _KEEP if k in c and not (k == "expires" and c.get("session"))} for c in cookies]
    blob = _dpapi(json.dumps({"saved": int(time.time()), "cookies": keep}).encode("utf-8"), protect=True)
    LOGIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=LOGIN_FILE.parent, suffix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(blob)
    os.replace(tmp, LOGIN_FILE)
    return len(keep)


def restore(port: int, policy: SecurityPolicy | None = None) -> int:
    """저장해 둔 쿠키를 새 전용 브라우저에 넣음. 넣은 쿠키 수"""
    policy = policy or SecurityPolicy.load()
    if not policy.keep_login:
        forget()
        return 0
    try:
        data = json.loads(_dpapi(LOGIN_FILE.read_bytes(), protect=False).decode("utf-8"))
    except FileNotFoundError:
        return 0
    except Exception:
        forget()                    # 다른 계정의 파일이거나 깨짐 → 버림
        return 0
    if policy.max_login_age_days and time.time() - data.get("saved", 0) > policy.max_login_age_days * 86400:
        forget()
        return 0
    cookies = [c for c in data.get("cookies", []) if _allowed(c, policy)]
    if cookies:
        _browser_call(port, "Storage.setCookies", {"cookies": cookies})
    return len(cookies)


def forget():
    try:
        LOGIN_FILE.unlink(missing_ok=True)
    except Exception:
        pass
