"""오류 기록 · 오류 보고(zip) 검사 — 실제 바탕화면·로그 폴더를 건드리지 않음
  ① 작업 실패가 errors.log 에 남음(사용자 이름은 ***)
  ② 보고 zip: report.txt · errors.log · 진단 파일, 프로필/쿠키는 없음
  ③ 화면 상태(대조 결과 표)가 report.txt 에 들어감
  ④ 시작 실패 → 보고 zip 자동 생성 + 알림창
  ⑤ 로그가 너무 커지면 잘라냄
"""
import os, sys, tempfile, zipfile, time
TMP = tempfile.mkdtemp()
os.environ["LOCALAPPDATA"] = TMP                      # APP_DIR → 임시 폴더
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from pathlib import Path
from core import report
from core.secure_browser.paths import APP_DIR, LOG_DIR, PROFILE_ROOT

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

check(str(APP_DIR).startswith(TMP), "시험용 임시 폴더 사용")
user = os.environ.get("USERNAME", "someone")

# ① 오류 기록
try:
    raise ValueError(f"C:\\Users\\{user}\\Desktop\\물품내역.xls 를 읽지 못함")
except ValueError as e:
    report.log_exception("작업 read_excel", e)
log = report.error_log().read_text(encoding="utf-8")
check("작업 read_excel" in log and "ValueError" in log, "오류가 errors.log 에 남음")
check(user not in log and "C:\\Users\\***" in log, "경로의 사용자 이름은 *** 로 가림")

# ② 보고 zip
LOG_DIR.mkdir(parents=True, exist_ok=True)
for i in range(4):
    (LOG_DIR / f"getCart_2026111{i}_000000.json").write_text("{}", encoding="utf-8"); time.sleep(0.02)
(PROFILE_ROOT / "default").mkdir(parents=True, exist_ok=True)
(PROFILE_ROOT / "default" / "Cookies").write_text("secret-cookie")
out = Path(TMP) / "desk"
z = report.make_report("9.9", {"상태": ["엑셀 3줄"]}, out_dir=out)
names = zipfile.ZipFile(z).namelist()
check(z.parent == out and z.name.startswith("장바구니대조_오류보고_") and z.suffix == ".zip", f"zip 생성 ({z.name})")
check({"report.txt", "errors.log"} <= set(names), "report.txt · errors.log 포함")
check(len([n for n in names if n.startswith("진단/")]) == 3, "진단 파일은 최근 3개만")
check(not any("Cookies" in n or "profile" in n.lower() for n in names), "브라우저 프로필·쿠키는 넣지 않음")
txt = zipfile.ZipFile(z).read("report.txt").decode("utf-8")
check("v9.9" in txt and "윈도우:" in txt and "메모리:" in txt and "엑셀 3줄" in txt, "PC 정보·상태가 report.txt 에 있음")
check(user not in txt, "report.txt 에도 사용자 이름 없음")
check("secret-cookie" not in zipfile.ZipFile(z).read("errors.log").decode("utf-8"), "쿠키 내용 없음")

# ③ 화면 상태
from PySide6.QtWidgets import QApplication
import app
from core.models import CartItem, ExcelRow
from core.matcher import match
qa = QApplication.instance() or QApplication([])
w = app.Main()
cart = [CartItem("1", "S", "모나미 보드마카 12색", "", 1, 15000, 15000)]
w.excel_rows = [ExcelRow(2, "보드마카", "", 1, "개", 15000, 15000), ExcelRow(3, "없는 물건", "", 1, "개", 500, 500)]
w.cart = cart
w.results = match(w.excel_rows, cart)
sec = w.report_sections("시험 오류")
z2 = report.make_report(app.VERSION, sec, out_dir=out)
t2 = zipfile.ZipFile(z2).read("report.txt").decode("utf-8")
check("시험 오류" in t2 and "2 · 일치 · 보드마카" in t2 and "3 · 장바구니에 없음" in t2, "대조 결과 표가 들어감")
check("동의어 사전:" in t2 and "매칭 기억:" in t2, "동의어·매칭 기억 상태가 들어감")
check(app.manual_path().name == "사용설명서.html", "사용설명서 경로")

# ④ 시작 실패
shown = []
class FakeUser32:
    def MessageBoxW(self, h, msg, title, flags): shown.append(msg); return 1
class FakeWindll:
    user32 = FakeUser32()
    def __getattr__(self, k): return getattr(__import__("ctypes").windll, k)
real_ctypes_windll = report.ctypes.windll
report.ctypes.windll = FakeWindll()
desk = report.desktop
report.desktop = lambda: out
try:
    report.startup_failure("9.9", RuntimeError("Qt 플랫폼 플러그인 없음"))
finally:
    report.ctypes.windll = real_ctypes_windll
    report.desktop = desk
check(shown and "오류 보고 파일" in shown[0] and report.REPORT_TO in shown[0], "시작 실패 → 알림창에 보고 파일·주소 안내")
check(len(list(out.glob("*.zip"))) == 3, "시작 실패 때 보고 zip 자동 생성")

# ⑤ 로그 크기 제한
report.error_log().write_text("x" * (report.MAX_LOG + 1000), encoding="utf-8")
report.log_error("크기 시험", "끝")
check(report.error_log().stat().st_size < report.MAX_LOG, "큰 로그는 잘라냄")

print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
