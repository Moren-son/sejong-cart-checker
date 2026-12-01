"""평소 브라우저 연결(확장 프로그램) 경로 검사 — python tests/test_bridge.py <작업폴더>

확장 프로그램 대신 '가짜 확장'이 같은 통신 규칙(extension/background.js)으로 프로그램에 붙고,
명령은 헤드리스 브라우저에 띄운 시험용 장바구니(tests/fixtures.py)에서 extension/cart.js 로 실행한다.
  ① 확장 ID가 아닌 Origin(웹페이지 등)은 접속 거절
  ② 확장으로 장바구니 읽기 → 대조 → 체크 (전용 브라우저 경로와 같은 결과)
  ③ 장바구니 탭이 로그인 화면이면 NeedLogin
  ④ 연결이 끊기면 connected() = False, 명령은 BrowserError
"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")
import os, sys, json, threading, http.server, functools, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
import websocket
from tests.fixtures import cart_html, make_excel
from core import gmarket
from core import secure_browser as browser
from core.secure_browser import bridge as br
from core.secure_browser.cdp import CDP, list_pages
from core.excel_io import read_excel
from core.matcher import match
from core.settle import is_bought

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

www = sys.argv[1] if len(sys.argv) > 1 else _tf.mkdtemp()
open(os.path.join(www, "cart.html"), "w", encoding="utf-8").write(cart_html())
open(os.path.join(www, "signin.html"), "w", encoding="utf-8").write("<html><body><header>로그인</header>login</body></html>")
make_excel(os.path.join(www, "물품내역.xls"))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"

PORT = 47699                                   # 실제 프로그램(47615)과 겹치지 않게
b = br.get()
check(b.start(PORT), f"통로 열림 ({b.error})")

# ① 엉뚱한 Origin
for origin in ("https://evil.example", "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", None):
    try:
        kw = {"origin": origin} if origin else {"suppress_origin": True}
        ws = websocket.create_connection(f"ws://127.0.0.1:{PORT}/cartchecker", timeout=3, **kw)
        ws.send(json.dumps({"type": "hello", "browser": "x"})); time.sleep(0.3)
        ok = not b.connected(); ws.close()
    except Exception:
        ok = True
    check(ok, f"Origin {origin} 거절")

# 가짜 확장: 헤드리스 브라우저의 탭 하나를 '장바구니 탭'으로 씀
label, exe = next(iter(browser.find_browsers().items()))
sess = browser.launch(label, exe, "about:blank", headless=True)
JS = gmarket.cart_js()
cart_url = {"u": base + "/cart.html"}


def tab():
    t = next(p for p in list_pages(sess.port) if p["url"].startswith(base) or p["url"] == "about:blank")
    return CDP(t["webSocketDebuggerUrl"])


def handle(m):
    cmd = m["cmd"]
    if cmd == "ping":
        return {"pong": True}
    with tab() as c:
        if cmd == "status":
            return {"browser": "시험", "cart": {"url": c.evaluate("location.href")}}
        if cmd == "open":
            if m.get("reload") or not c.evaluate("location.href").startswith(base):
                c.call("Page.enable"); c.call("Page.navigate", {"url": cart_url["u"]}); time.sleep(1.0)
            return {"url": c.evaluate("location.href")}
        if cmd == "call":
            href = c.evaluate("location.href")
            if "cart.html" not in href:
                raise RuntimeError("not_cart:" + href)
            expr = "(() => {" + JS + "\n;return globalThis.__cc[%s](...%s);})()" % (json.dumps(m["fn"]), json.dumps(m.get("args") or []))
            return c.evaluate(expr, await_promise=True, timeout=120)
        if cmd == "front":
            return True
    raise RuntimeError("unknown_cmd")


def fake_extension(stop):
    ws = websocket.create_connection(f"ws://127.0.0.1:{PORT}/cartchecker", origin=f"chrome-extension://{br.EXT_IDS[0]}")
    ws.send(json.dumps({"type": "hello", "browser": "시험", "version": "1.0.0"}))
    ws.settimeout(0.5)
    while not stop.is_set():
        try:
            m = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        except Exception:
            break
        try:
            ws.send(json.dumps({"id": m["id"], "ok": True, "result": handle(m)}))
        except Exception as e:
            ws.send(json.dumps({"id": m["id"], "ok": False, "error": str(e).replace("페이지 스크립트 오류: ", "")}))
    ws.close()


stop = threading.Event()
th = threading.Thread(target=fake_extension, args=(stop,), daemon=True); th.start()
t = time.time()
while not b.connected() and time.time() - t < 5:
    time.sleep(0.1)
check(b.connected(), "가짜 확장 연결됨")
s = b.session()
check(s is not None and s.via_extension and s.external and "시험" in s.label, f"세션 = 평소 브라우저 ({s and s.label})")

# ② 읽기 → 대조 → 체크
gmarket.CART_URL = cart_url["u"]
items, st = gmarket.read_cart(s, progress=lambda m: None)
check(len(items) >= 30 and st.get("parsed") == len(items), f"장바구니 {len(items)}개 읽음")
cdp_items, _ = gmarket.read_cart(sess.port, progress=lambda m: None)
check([(c.uid, c.name, c.total) for c in items] == [(c.uid, c.name, c.total) for c in cdp_items], "전용 브라우저 경로와 같은 결과")
res = match(read_excel(os.path.join(www, "물품내역.xls")), items)
uids = sorted({r.cart.uid for r in res if is_bought(r)})
sel = gmarket.select_items(s, uids)
check(sorted(sel["checked"]) == uids and not sel["missing"], f"체크 {len(sel['checked'])}/{len(uids)}")
check((sel.get("summary") or {}).get("pay"), f"총 결제금액 읽음 ({(sel.get('summary') or {}).get('pay')})")

# ③ 로그인 화면
cart_url["u"] = base + "/signin.html"
try:
    gmarket.read_cart(s, progress=lambda m: None)
    check(False, "로그인 화면 → NeedLogin")
except gmarket.NeedLogin:
    check(True, "로그인 화면 → NeedLogin")

# ④ 끊김
stop.set(); th.join(3)
t = time.time()
while b.connected() and time.time() - t < 5:
    time.sleep(0.1)
check(not b.connected(), "확장이 끊기면 연결 해제")
try:
    b.call("status", timeout=2); check(False, "끊긴 뒤 명령 → 오류")
except browser.BrowserError:
    check(True, "끊긴 뒤 명령 → 오류")

b.stop(); browser.close(sess)
print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
