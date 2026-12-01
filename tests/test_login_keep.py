"""로그인 유지(세션 쿠키 보관·복원) 검사 — 가짜 사이트(127.0.0.1), 임시 폴더만 사용
  ① 세션 쿠키가 전용 브라우저를 닫았다 다시 띄워도 남음(새로 띄울 때 복원)
  ② login.dat 은 암호화돼 쿠키 이름·값이 보이지 않음
  ③ 허용 사이트가 아닌 쿠키는 저장하지 않음
  ④ 공용 PC 모드(로그인 유지 끔)면 저장하지 않고 있던 파일도 지움
  ⑤ [로그인 정보 지우기] → 파일 삭제, 다음 실행에 복원 안 됨
  ⑥ 보관 기간이 지난 파일은 복원하지 않음
"""
import os, sys, tempfile, threading, http.server, json, time
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="cc_test_")
os.environ["CARTCHECKER_TEST_HOSTS"] = "127.0.0.1"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from core import secure_browser as sb
from core.secure_browser import login_store
from core.secure_browser.paths import LOGIN_FILE
from core.secure_browser.login_store import _browser_call

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        if self.path == "/login":
            self.send_header("Set-Cookie", "lat=SECRET-session-token; Path=/; HttpOnly")
        self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(b"<html>ok</html>")
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/"
label, exe = next(iter(sb.find_browsers().items()))
pol = sb.SecurityPolicy.load(); pol.attach_ports = []


def names(port):
    return sorted(c["name"] for c in _browser_call(port, "Storage.getCookies")["cookies"] if c["domain"] == "127.0.0.1")


def launch(p=pol, start="about:blank"):
    return sb.launch(label, exe, start, headless=True, policy=p)


# ① 로그인 → 닫기 → 다시 띄우기
s = launch(start=url + "login")
time.sleep(1.5)
_browser_call(s.port, "Storage.setCookies", {"cookies": [{"name": "other", "value": "x", "domain": "example.com", "path": "/"}]})
check(names(s.port) == ["lat"], "처음: 세션 쿠키 lat 있음")
sb.close(s)
check(LOGIN_FILE.exists(), "닫을 때 login.dat 저장")
raw = LOGIN_FILE.read_bytes()
check(b"lat" not in raw and b"SECRET" not in raw and b"127.0.0.1" not in raw, "② 파일은 암호화(이름·값이 보이지 않음)")
data = json.loads(login_store._dpapi(raw, protect=False))
check([c["domain"] for c in data["cookies"]] == ["127.0.0.1"], "③ 허용 사이트 쿠키만 저장(example.com 제외)")
check("expires" not in data["cookies"][0], "세션 쿠키는 세션 쿠키로 보관")

s = launch(start=url)
time.sleep(1.0)
check(names(s.port) == ["lat"], "① 다시 띄운 전용 브라우저에 로그인 쿠키 복원")
from core.secure_browser.cdp import list_pages
check(any(p["url"].startswith(url) for p in list_pages(s.port)), "복원 뒤 시작 페이지로 이동")
sb.close(s)

# ⑥ 오래된 파일
saved = json.loads(login_store._dpapi(LOGIN_FILE.read_bytes(), protect=False))
saved["saved"] = int(time.time()) - 40 * 86400
LOGIN_FILE.write_bytes(login_store._dpapi(json.dumps(saved).encode(), protect=True))
s = launch()
check(names(s.port) == [] and not LOGIN_FILE.exists(), "⑥ 보관 기간 지난 로그인은 복원 안 하고 삭제")
s.ephemeral = True; s.profile = ""; sb.close(s)          # 이 실행분은 저장하지 않고 닫기
sb.clear_login_data()

# ④ 공용 PC 모드
s = launch(start=url + "login"); time.sleep(1.5); sb.close(s)
check(LOGIN_FILE.exists(), "(준비) 로그인 유지 모드에서 저장됨")
pub = sb.SecurityPolicy.load(); pub.attach_ports = []; pub.keep_login = False
s = launch(p=pub)
check(not LOGIN_FILE.exists(), "④ 공용 PC 모드로 띄우면 저장된 로그인 삭제")
check(names(s.port) == [], "④ 공용 PC 모드에는 복원 안 함")
sb.close(s)
check(not LOGIN_FILE.exists(), "④ 공용 PC 모드는 닫을 때도 저장 안 함")

# ⑤ 로그인 정보 지우기
s = launch(start=url + "login"); time.sleep(1.5)
check(sb.save_login(s) == 1, "실행 중 저장(save_login)")
sb.clear_login_data()
check(not LOGIN_FILE.exists(), "⑤ [로그인 정보 지우기] → login.dat 삭제")
s = launch()
check(names(s.port) == [], "⑤ 지운 뒤 다시 띄우면 로그인 없음")
sb.close(s)

# 사용자가 연 크롬(external)은 저장 안 함
check(sb.save_login(sb.BrowserSession(port=1, pid=None, label="x", external=True)) == 0, "사용자가 연 크롬은 저장하지 않음")

sb.clear_login_data()
print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
