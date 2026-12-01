import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from core import secure_browser as sb
from core.secure_browser import profile, paths

pol = sb.SecurityPolicy.load()
assert pol.host_allowed("https://cart.gmarket.co.kr/ko/pc/cart/")
assert pol.host_allowed("https://www.11st.co.kr/cart")
assert not pol.host_allowed("https://evil-gmarket.co.kr.attacker.com/")
assert not pol.host_allowed("https://notgmarket.co.kr/")
print("host allowlist OK")

label, exe = next(iter(sb.find_browsers().items()))
pol.keep_login = False
s = sb.launch(label, exe, "about:blank", headless=True, policy=pol)
assert s.ephemeral and os.path.isdir(s.profile), s
try:
    sb.connect_page(s.port, "example", "https://example.com/")
    raise SystemExit("허용되지 않은 사이트 연결이 막히지 않음")
except sb.NotAllowed as e:
    print("blocked:", e)
prof = s.profile
sb.close(s)
assert not os.path.exists(prof), "임시 프로필이 남아 있음"
print("ephemeral profile wiped OK")

pol.keep_login = True
s = sb.launch(label, exe, "about:blank", headless=True, policy=pol)
assert not s.ephemeral and s.profile == str(paths.PERSIST_PROFILE)
sb.close(s)
assert paths.PERSIST_PROFILE.exists()
sb.clear_login_data()
assert not paths.PERSIST_PROFILE.exists()
print("persistent profile + clear OK")
