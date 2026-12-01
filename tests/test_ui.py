import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, threading, http.server, functools, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
from tests.fixtures import cart_html, make_excel
from core import gmarket
from core import secure_browser as browser
www, out = sys.argv[1], sys.argv[2]
open(os.path.join(www, "cart.html"), "w", encoding="utf-8").write(cart_html(300))
make_excel(os.path.join(www, "물품내역.xls"))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
gmarket.CART_URL, gmarket.HOST = f"http://127.0.0.1:{srv.server_port}/cart.html", "cart.html"
import app
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QFont
qa = QApplication([]); qa.setFont(QFont("Noto Sans CJK KR", 10))
QMessageBox.warning = staticmethod(lambda *a, **k: print("WARN", a[2] if len(a) > 2 else a))
w = app.Main(); w.show()
def pump(n=20):
    for _ in range(n): qa.processEvents(); time.sleep(0.02)
pump(); w.grab().save(out + "_start.png")
label, exe = next(iter(browser.find_browsers().items()))
w.session = browser.launch(label, exe, "about:blank", headless=True)
w.load_excel(os.path.join(www, "물품내역.xls")); pump()
w.grab().save(out + "_loaded.png")
w.run_compare()
t = time.time()
while not w.results and time.time() - t < 40:
    pump(1)
pump()
w.tbl.selectRow(0); pump()
w.grab().save(out + "_result.png")
print("results", len(w.results), "|", w.totals.text(), "|", w.b_check.text())
# 확인할 것이 없을 때 완료 띠
for r in w.results:
    if r.status not in ("배송비",): r.status = "일치"
w.show_rows(); pump(); w.grab().save(out + "_done.png")
browser.close(w.session)
