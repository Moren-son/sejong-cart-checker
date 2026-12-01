"""이미 디버그 모드로 떠 있는 크롬(예전 실행.bat 방식)에 붙기: 새 창 없이 탭만 추가, 같은 탭 재사용, 프로그램이 닫지 않음"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, socket, subprocess, tempfile, time, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
from core import secure_browser as sb
from core.secure_browser.launcher import use_tab

import threading, http.server, functools
www = tempfile.mkdtemp(prefix="cc-www-"); open(os.path.join(www, "cart.html"), "w").write("<html>cart</html>")
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
CART = f"http://127.0.0.1:{srv.server_port}/cart.html"
label, exe = next(iter(sb.find_browsers().items()))
sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
prof = tempfile.mkdtemp(prefix="cc-ext-")
# 사용자가 따로 띄운 크롬 흉내 (실행.bat 처럼 디버그 포트 + 별도 프로필)
proc = subprocess.Popen([exe, f"--remote-debugging-port={port}", f"--user-data-dir={prof}", "--headless=new",
                         "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        if sb.is_alive(port): break
        time.sleep(0.25)
    pol = sb.SecurityPolicy.load(); pol.attach_ports = [port]
    s = sb.launch(label, exe, CART, policy=pol)   # 새 브라우저를 띄우지 않고 붙어야 함
    assert s.external and s.port == port and s.pid is None, s
    n1 = len(sb.list_pages(port))
    use_tab(port, CART, pol)                       # 같은 사이트 탭이 있으면 재사용
    assert len(sb.list_pages(port)) == n1, "탭이 또 늘어남"
    sb.close(s)
    assert sb.is_alive(port), "사용자가 연 크롬을 닫아 버림"
    print(f"attach OK: {s.label}, 탭 {n1}개, 닫지 않음")
finally:
    proc.kill(); time.sleep(1); shutil.rmtree(prof, ignore_errors=True)
