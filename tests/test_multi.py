"""예산 여러 개(엑셀 2개) → 한 번에 대조·체크 → 예산별 결과 파일.  예산별 결제 합 = 전체 = 장바구니 화면 금액"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, threading, http.server, functools
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import xlrd, xlwt
from tests.fixtures import cart_html, EXCEL
from core import gmarket
from core import secure_browser as browser
from core.excel_io import read_excel, write_result
from core.matcher import match
from core.settle import is_bought, settle, sources

www = sys.argv[1]
open(os.path.join(www, "cart.html"), "w", encoding="utf-8").write(cart_html(300))
# 예산 A: 홀수 줄, 예산 B: 짝수 줄  (같은 판매자 상품이 두 예산에 걸치게)
paths = []
for name, part in (("예산A_교과", EXCEL[0::2]), ("예산B_방과후", EXCEL[1::2])):
    wb = xlwt.Workbook(); ws = wb.add_sheet("Sheet1")
    for c, h in enumerate(["품명", "규격", "수량", "단위", "예상단가", "예상금액", "용도"]): ws.write(0, c, h)
    for r, (n, s, q, p, a) in enumerate(part, start=1):
        ws.write(r, 0, n); ws.write(r, 1, s); ws.write(r, 2, q); ws.write(r, 4, p); ws.write(r, 5, a); ws.write(r, 6, name)
    p = os.path.join(www, f"{name}.xls"); wb.save(p); paths.append(p)

srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
gmarket.CART_URL, gmarket.HOST = f"http://127.0.0.1:{srv.server_port}/cart.html", "cart.html"
label, exe = next(iter(browser.find_browsers().items()))
s = browser.launch(label, exe, "about:blank", headless=True)
try:
    items, _ = gmarket.read_cart(s.port)
    rows = read_excel(paths[0]) + read_excel(paths[1])
    res = match(rows, items)
    used = [r.cart.uid for r in res if is_bought(r)]
    sel = gmarket.select_items(s.port, sorted(set(used)))
    gmarket.refresh_cart_info(res, sel["items"])
    pay = sel["summary"]["pay"]
finally:
    browser.close(s)

total = settle(res, pay)
print(f"전체: 상품 {total.goods:,} + 배송비 {total.ship:,} = {total.pay:,} / 화면 {pay:,} / 엑셀 {total.excel_total:,}")
assert total.screen_diff == 0
budgets = [settle(res, pay, source=src) for src in sources(res)]
for src, b in zip(sources(res), budgets):
    print(f"  {os.path.basename(src)}: 상품 {b.goods:,} + 배송비 {b.ship:,} = {b.pay:,} (엑셀 {b.excel_total:,}, 차이 {b.diff:+,})")
    for ln in b.lines:
        if ln.kind == "ship":
            print(f"      배송비 {ln.spec} {ln.amount:,}  {ln.note}")
assert sum(b.pay for b in budgets) == total.pay, "예산별 합 ≠ 전체"
assert sum(b.ship for b in budgets) == total.ship
assert sum(b.excel_total for b in budgets) == total.excel_total
# 같은 판매자 배송비는 한 예산에만
ship_sellers = [ln.spec for b in budgets for ln in b.lines if ln.kind == "ship"]
assert len(ship_sellers) == len(set(ship_sellers)), ship_sellers

for src, b in zip(paths, budgets):
    out = write_result(src, res, b, os.path.join(www, f"물품내역_결제_{os.path.basename(src)}"), overall=total)
    sh = xlrd.open_workbook(str(out)).sheet_by_index(0)
    assert sh.nrows - 1 == len(b.lines) and sum(sh.row_values(r)[5] for r in range(1, sh.nrows)) == b.pay
    assert all(sh.cell_value(r, 2) and str(sh.cell_value(r, 3)).strip() for r in range(1, sh.nrows))
    last = [0, 0, 0, 0, 0, b.pay]
    sh2 = xlrd.open_workbook(str(out)).sheet_by_index(1)
    n_rows = sum(1 for r in res if r.excel.source == os.path.normpath(src))
    print(f"  saved {out.name}: 1시트 {sh.nrows - 1}줄 합계 {last[5]:,.0f} / 2시트 대조 {n_rows}줄")
print("multi OK")
