import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, threading, http.server, functools, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tests.fixtures import cart_html, make_excel
from core import gmarket
from core import secure_browser as browser
from core.excel_io import read_excel, write_result
from core.matcher import match, unmatched_cart
from core.settle import is_bought, settle

www = sys.argv[1]
open(os.path.join(www, "cart.html"), "w", encoding="utf-8").write(cart_html())
make_excel(os.path.join(www, "물품내역.xls"))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/cart.html"
gmarket.CART_URL, gmarket.HOST = url, "cart.html"

label, exe = next(iter(browser.find_browsers().items()))
s = browser.launch(label, exe, "about:blank", headless=True)
print("browser", label, "port", s.port)
t0 = time.time()
items, st = gmarket.read_cart(s.port, progress=lambda m: None)
print(f"read {len(items)} items in {time.time()-t0:.1f}s state={ {k:st[k] for k in ('header','rows','parsed')} }")
for c in items: 
    if c.name.startswith(("한샘","롯데","마헤","(학습")) or not c.available: print("  ", c)
rows = read_excel(os.path.join(www, "물품내역.xls"))
print("excel rows", len(rows), "sum", sum(r.amount for r in rows))
res = match(rows, items)
for r in res:
    print(f"{r.excel.row:>3} {r.status:<10} {r.excel.name[:22]:<24} {r.excel.amount:>8,} → {(r.cart.name[:24] if r.cart else '-'):<26} {r.cart_amount:>8,} {r.diff:>+7,} {r.score:.2f} {r.note}")
uids = sorted({r.cart.uid for r in res if is_bought(r)})
sel = gmarket.select_items(s.port, uids)
print("selected", len(sel["checked"]), "missing", sel["missing"], "summary", sel["summary"])
print("refreshed", gmarket.refresh_cart_info(res, sel["items"]))
st = settle(res, (sel["summary"] or {}).get("pay"))
print(f"settle: goods {st.goods:,} + ship {st.ship:,} = pay {st.pay:,} / excel {st.excel_total:,} diff {st.diff:+,}"
      f" / screen {st.screen_pay} screen_diff {st.screen_diff}")
for ln in st.lines:
    if ln.kind == "ship" or ln.note:
        print(f"   {ln.kind:<4} {ln.name[:22]:<24} {ln.spec[:12]:<14} {ln.qty:>3} {ln.price:>8,} {ln.amount:>8,}  {ln.note}")
print("excluded", [(r.excel.row, r.status) for r in st.excluded])
out = write_result(os.path.join(www, "물품내역.xls"), res, st, os.path.join(www, "결제.xls"))
print("saved", out)
import xlrd
b = xlrd.open_workbook(str(out))
s0 = b.sheet_by_index(0)
print("sheet0", s0.name, s0.nrows, "rows; header", s0.row_values(0), "; last", s0.row_values(s0.nrows - 1))
assert s0.nrows - 1 == len(st.lines) and "합계" not in [s0.cell_value(r, 0) for r in range(s0.nrows)]   # 합계 줄 없음
assert sum(s0.row_values(r)[5] for r in range(1, s0.nrows)) == st.pay
assert all(s0.cell_value(r, 2) and str(s0.cell_value(r, 3)).strip() for r in range(1, s0.nrows))   # 수량·단위(필수*)
print("sheet1", b.sheet_by_index(1).name, b.sheet_by_index(1).nrows, "rows")
browser.close(s)
