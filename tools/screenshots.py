"""사용설명서용 화면 캡처 (가짜 장바구니 · 가짜 엑셀, 맑은 고딕)

    python tools/screenshots.py      → docs/img/*.png
"""
import os, sys, tempfile, threading, http.server, functools, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()          # 실제 로그인·기억 파일을 건드리지 않음
from tests.fixtures import cart_html, make_excel
from core import gmarket
from core import secure_browser as browser

www = tempfile.mkdtemp()
out = os.path.join(ROOT, "docs", "img"); os.makedirs(out, exist_ok=True)
open(os.path.join(www, "cart.html"), "w", encoding="utf-8").write(cart_html(300))
make_excel(os.path.join(www, "물품내역.xls"))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
    type("Q", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None}), directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
gmarket.CART_URL, gmarket.HOST = f"http://127.0.0.1:{srv.server_port}/cart.html", "cart.html"

import app
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QFont, QFontDatabase
qa = QApplication([])
fid = QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\malgun.ttf")
QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\malgunbd.ttf")
sym = QFontDatabase.addApplicationFont(r"C:\Windows\Fonts\seguisym.ttf")      # ⋯ 기호
fam = QFontDatabase.applicationFontFamilies(fid)[0] if fid >= 0 else "Malgun Gothic"
f = QFont(fam, 10)
if sym >= 0:
    f.setFamilies([fam, QFontDatabase.applicationFontFamilies(sym)[0]])
qa.setFont(f)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
app.first_run_checks = lambda w: None


def pump(n=20):
    for _ in range(n):
        qa.processEvents(); time.sleep(0.02)


w = app.Main(); w.resize(1180, 760); w.show()
pump(); w.grab().save(os.path.join(out, "1_start.png"))
label, exe = next(iter(browser.find_browsers().items()))
w.session = browser.launch(label, exe, "about:blank", headless=True)
w.load_excel(os.path.join(www, "물품내역.xls")); pump()
pass
from core.models import ExcelRow                        # 캡처용: 이름이 달라 '가장 비슷한 상품'이 제안되는 줄 하나
w.excel_rows.append(ExcelRow(len(w.excel_rows) + 2, "설거지 장갑", "", 1, "개", 28790, 28790, source=w.excel_rows[0].source))
w.select_in_cart = lambda auto=False: None             # 캡처용: 자동 체크 생략
w.run_compare()
t = time.time()
while not w.results and time.time() - t < 60:
    pump(1)
pump()
k = next(k for k in range(w.tbl.rowCount()) if w.selected() is None and
         w.results[w.tbl.item(k, 2).data(app.Qt.UserRole)].via == "suggest")
w.tbl.setCurrentCell(k, 2); pump()
w.grab().save(os.path.join(out, "3_result.png"))
browser.close(w.session)
print("saved to", out)
