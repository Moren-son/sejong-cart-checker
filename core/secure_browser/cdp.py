"""
경량 CDP(크롬 개발자 프로토콜) 클라이언트
  * 127.0.0.1 전용, 프록시 우회
  * Origin 헤더를 보내지 않음(--remote-allow-origins 없이 접속 → 웹페이지의 포트 접근은 크롬이 계속 차단)
  * 허용된 사이트(policy.allowed_hosts)의 탭에만 붙고 스크립트를 실행
"""
from __future__ import annotations

import json
import time
import urllib.request
from collections import deque
from urllib.parse import quote

import websocket

from .policy import SecurityPolicy

_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class BrowserError(RuntimeError):
    pass


class NotAllowed(BrowserError):
    pass


def http_json(port: int, path: str, method: str = "GET", timeout: float = 2.0):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with _NO_PROXY.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def is_alive(port: int) -> bool:
    try:
        http_json(port, "/json/version", timeout=1.0)
        return True
    except Exception:
        return False


def list_pages(port: int) -> list[dict]:
    return [t for t in http_json(port, "/json/list") if t.get("type") == "page"]


def open_tab(port: int, url: str, policy: SecurityPolicy | None = None) -> dict:
    policy = policy or SecurityPolicy.load()
    if not (url == "about:blank" or policy.host_allowed(url)):
        raise NotAllowed(f"허용되지 않은 주소예요: {url}")
    return http_json(port, "/json/new?" + quote(url, safe=":/?=&#%"), method="PUT")


def activate(port: int, target_id: str):
    try:
        _NO_PROXY.open(f"http://127.0.0.1:{port}/json/activate/{target_id}", timeout=2).read()
    except Exception:
        pass


class CDP:
    def __init__(self, ws_url: str):
        try:
            self.ws = websocket.create_connection(ws_url, timeout=30, suppress_origin=True)
        except Exception as e:
            raise BrowserError(f"브라우저 탭에 연결하지 못했어요: {e}")
        self._id = 0
        self.events: deque[dict] = deque(maxlen=5000)

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _recv(self, timeout: float) -> dict | None:
        self.ws.settimeout(timeout)
        try:
            return json.loads(self.ws.recv())
        except websocket.WebSocketTimeoutException:
            return None

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0) -> dict:
        self._id += 1
        my = self._id
        self.ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = self._recv(max(0.1, end - time.time()))
            if msg is None:
                continue
            if msg.get("id") == my:
                if "error" in msg:
                    raise BrowserError(f"{method} 실패: {msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise BrowserError(f"{method} 응답 시간 초과")

    def pump(self, seconds: float):
        end = time.time() + seconds
        while time.time() < end:
            msg = self._recv(max(0.05, end - time.time()))
            if msg and "method" in msg:
                self.events.append(msg)

    def evaluate(self, expr: str, await_promise: bool = False, timeout: float = 60.0):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                           "awaitPromise": await_promise}, timeout=timeout)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise BrowserError(f"페이지 스크립트 오류: {d.get('exception', {}).get('description') or d.get('text')}")
        return r.get("result", {}).get("value")


def connect_page(port: int, host_part: str, url: str) -> tuple[CDP, dict]:
    """host_part가 들어간 허용 사이트 탭에 연결(없으면 url로 새 탭)"""
    policy = SecurityPolicy.load()
    if not policy.host_allowed(url):
        raise NotAllowed(f"허용되지 않은 주소예요: {url}")
    t = next((p for p in list_pages(port)
              if host_part in p.get("url", "") and policy.host_allowed(p.get("url", ""))), None)
    if t is None:
        t = open_tab(port, url, policy)
        time.sleep(1.0)
    activate(port, t["id"])
    return CDP(t["webSocketDebuggerUrl"]), t
