"""장바구니 최종 금액(체크 후) ↔ 결과 엑셀 대조: ① 일치 ② 판매자 할인 ③ 엑셀에 없는 상품이 체크됨"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, threading, http.server, functools
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
from tests.fixtures import cart_html, make_excel
from core import gmarket
from core import secure_browser as browser
from core.excel_io import read_excel
from core.matcher import match
from core.settle import is_bought, settle
from core.verify import verify

www = sys.argv[1]
make_excel(os.path.join(www, "물품내역.xls"))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
label, exe = next(iter(browser.find_browsers().items()))


def run(page, discount=None, extra=0):
    open(os.path.join(www, page), "w", encoding="utf-8").write(cart_html(300, discount))
    gmarket.CART_URL, gmarket.HOST = f"http://127.0.0.1:{srv.server_port}/{page}", page
    s = browser.launch(label, exe, "about:blank", headless=True)
    try:
        items, _ = gmarket.read_cart(s.port)
        res = match(read_excel(os.path.join(www, "물품내역.xls")), items)
        uids = sorted({r.cart.uid for r in res if is_bought(r)})
        free = [c.uid for c in items if c.available and c.uid not in uids][:extra]   # 엑셀에 없는 상품도 체크
        sel = gmarket.select_items(s.port, uids + free)
    finally:
        browser.close(s)
    gmarket.refresh_cart_info(res, sel["items"])
    pay = sel["summary"]["pay"]
    st = settle(res, pay)
    mm = verify(res, st, pay, sel["groups"], sel["items"], [u for u in sel["missing"] if u in uids])
    n_sum = sum(1 for g in sel["groups"].values() if "order" in g)
    print(f"[{page}] 화면 {pay:,} / 엑셀 {st.pay:,} · 요약 상자 {n_sum}개 읽음 · 불일치 {len(mm)}건")
    for m in mm:
        print("   ", m.text())
    return mm

mm = run("ok.html")
assert mm == [], "일치해야 함"
mm = run("disc.html", discount={"아이오오몰": 1000})
assert [m.kind for m in mm] == ["판매자", "전체"] and mm[0].what == "아이오오몰" and mm[0].diff == -1000, mm
assert "할인 1,000원" in mm[0].detail and not mm[1].detail, mm[1]          # 전체 차이는 판매자 할인으로 모두 설명됨
mm = run("extra.html", extra=1)
assert any(m.kind == "체크" and "엑셀에 없는 상품" in m.detail for m in mm), mm
assert not [m for m in mm if m.kind == "전체"][0].detail, "전체 차이는 체크된 상품으로 모두 설명돼야 함"
print("verify OK")
