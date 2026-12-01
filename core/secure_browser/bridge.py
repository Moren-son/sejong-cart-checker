"""
bridge.py — 평소 쓰는 엣지·크롬(이미 지마켓에 로그인된 창)과 연결하는 통로

브라우저 확장 프로그램(extension/)이 127.0.0.1:PORT 로 접속해 오면, 프로그램은 정해진 명령만 보냄
  status / open(장바구니 탭 찾기·열기·새로고침) / call(cart.js 의 정해진 함수) / front(탭 앞으로)

전용 브라우저(launcher.py) 방식과 다른 점
  · 새 창·새 프로필·디버깅 포트가 없음 → 평소 브라우저 로그인을 그대로 씀(매일 다시 로그인할 필요 없음)
  · 쿠키를 읽거나 저장하지 않음(확장 권한도 *.gmarket.co.kr 의 화면 읽기·체크뿐)
보안
  · 127.0.0.1 에만 열림(바깥 PC에서 접속 불가)
  · Origin 이 우리 확장(EXT_IDS)일 때만 받음 → 웹페이지가 이 포트로 접속해도 거절(웹페이지는 Origin 을 바꿀 수 없음)
  · 확장 쪽도 명령 목록·함수 목록이 고정이라, 이 포트에 붙은 프로그램이 할 수 있는 일은 '장바구니 읽기·체크'뿐
"""
from __future__ import annotations

import itertools
import json
import os
import queue
import threading
import time
from dataclasses import dataclass, field

from .cdp import BrowserError

PORT = 47615
PATH = "/cartchecker"
# 확장 ID: extension/manifest.json 의 "key" 로 고정(압축 해제 설치). 스토어에 올리면 그 ID를 여기에 추가
EXT_IDS = ["mgjifgfbppkfjajnecmjnfhpenddegdf"]


def _origins() -> list[str]:
    ids = EXT_IDS + [x for x in os.environ.get("CARTCHECKER_TEST_EXT_IDS", "").split(",") if x]   # 자동 테스트 전용
    return [f"{scheme}://{i}" for i in ids for scheme in ("chrome-extension", "extension")]


@dataclass
class _Client:
    conn: object
    browser: str
    version: str
    since: float = field(default_factory=time.time)
    lock: threading.Lock = field(default_factory=threading.Lock)
    pending: dict = field(default_factory=dict)


@dataclass
class ExtSession:
    """확장으로 연결된 평소 브라우저. BrowserSession 과 같은 자리에 씀"""
    label: str
    port: int | None = None
    pid: int | None = None
    profile: str = ""
    ephemeral: bool = False
    external: bool = True      # 사용자가 연 브라우저 — 프로그램이 닫지 않음
    via_extension: bool = True


class Bridge:
    def __init__(self):
        self.clients: list[_Client] = []
        self.error = ""
        self._ids = itertools.count(1)
        self._server = None
        self._lock = threading.Lock()

    # ── 서버
    def start(self, port: int = PORT) -> bool:
        if self._server is not None:
            return True
        try:
            from websockets.sync.server import serve
            import logging
            log = logging.getLogger("cartchecker.bridge"); log.propagate = False; log.addHandler(logging.NullHandler())
            self._server = serve(self._handle, "127.0.0.1", port, origins=_origins(), logger=log,
                                 max_size=32 * 2**20, ping_interval=20, ping_timeout=20)
        except ImportError:
            self.error = "websockets 없음"
            return False
        except OSError:
            self.error = f"포트 {port}를 쓸 수 없음(장바구니 대조가 이미 켜져 있나요?)"
            return False
        threading.Thread(target=self._server.serve_forever, name="bridge", daemon=True).start()
        threading.Thread(target=self._keepalive, name="bridge-ping", daemon=True).start()
        return True

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server = None

    def _handle(self, conn):
        req = getattr(conn, "request", None)
        if req is not None and req.path != PATH:
            conn.close(); return
        try:
            hello = json.loads(conn.recv(timeout=10))
        except Exception:
            conn.close(); return
        if hello.get("type") != "hello":
            conn.close(); return
        c = _Client(conn, str(hello.get("browser") or "브라우저")[:20], str(hello.get("version") or "")[:20])
        with self._lock:
            self.clients.append(c)
        try:
            for raw in conn:
                try:
                    m = json.loads(raw)
                except Exception:
                    continue
                q = c.pending.pop(m.get("id"), None)
                if q is not None:
                    q.put(m)
        except Exception:
            pass
        finally:
            with self._lock:
                if c in self.clients:
                    self.clients.remove(c)
            for q in list(c.pending.values()):
                q.put({"ok": False, "error": "disconnected"})

    def _keepalive(self):
        # 확장 쪽 서비스 워커는 메시지가 오가야 깨어 있음 → 20초마다 ping
        while self._server is not None:
            time.sleep(20)
            for c in list(self.clients):
                try:
                    self._send(c, "ping", timeout=10)
                except Exception:
                    pass

    # ── 명령
    def _send(self, c: _Client, cmd: str, timeout: float = 30.0, **kw):
        i = next(self._ids)
        q: queue.Queue = queue.Queue()
        c.pending[i] = q
        with c.lock:
            c.conn.send(json.dumps({"id": i, "cmd": cmd, **kw}))
        try:
            m = q.get(timeout=timeout)
        except queue.Empty:
            c.pending.pop(i, None)
            raise BrowserError(f"브라우저 응답이 없어요({cmd}). 브라우저 창이 열려 있는지 확인해 주세요.")
        if not m.get("ok"):
            raise ExtError(m.get("error") or "확장 오류")
        return m.get("result")

    def connected(self) -> bool:
        return bool(self.clients)

    def pick(self) -> _Client | None:
        """여러 브라우저(엣지·크롬)가 연결돼 있으면 장바구니 탭이 열린 쪽 → 가장 최근에 연결된 쪽"""
        cs = list(self.clients)
        if len(cs) <= 1:
            return cs[0] if cs else None
        for c in sorted(cs, key=lambda x: -x.since):
            try:
                if (self._send(c, "status", timeout=5) or {}).get("cart"):
                    return c
            except Exception:
                pass
        return max(cs, key=lambda x: x.since)

    def call(self, cmd: str, timeout: float = 30.0, **kw):
        c = self.pick()
        if c is None:
            raise BrowserError("평소 브라우저와 연결돼 있지 않아요. 엣지·크롬에 '장바구니 대조 연결' 확장을 설치했는지 확인해 주세요.")
        return self._send(c, cmd, timeout=timeout, **kw)

    def session(self) -> ExtSession | None:
        """화면 표시용(기다리지 않음). 실제 명령은 call() 때 장바구니 탭이 있는 브라우저를 고름"""
        cs = list(self.clients)
        if not cs:
            return None
        names = sorted({c.browser for c in cs})
        return ExtSession(label="평소 쓰는 " + "·".join(names))


class ExtError(BrowserError):
    pass


_bridge = Bridge()


def get() -> Bridge:
    return _bridge
