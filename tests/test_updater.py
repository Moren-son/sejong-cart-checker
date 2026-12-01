"""자동 업데이트 검사 (인터넷 없이) — python tests/test_updater.py
  ① 새 버전 판단: 더 높은 버전만, 초안·사전배포·zip 없는 Release 는 무시, 저장소 미설정이면 확인 안 함
  ② 믿을 수 없는 주소는 거절
  ③ SHA-256 이 다르면 설치 안 함 / 맞으면 풀어서 CartChecker.exe 폴더를 돌려줌
  ④ 폴더 밖으로 풀리는 zip 거절
  ⑤ apply: 프로그램이 끝난 뒤 덮어쓰기(_internal 은 새 것과 똑같이, 사용자가 둔 다른 파일은 그대로)
"""
import os, sys, tempfile
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="cc_test_")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")
import hashlib, io, json, shutil, subprocess, time, zipfile
from pathlib import Path
from core import updater

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

def make_zip(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
    return b.getvalue()

good = make_zip({"장바구니대조_v3.5/CartChecker.exe": b"NEW", "장바구니대조_v3.5/_internal/lib.dll": b"newlib"})
sha = hashlib.sha256(good).hexdigest()
REL = {"tag_name": "v3.5", "body": "바뀐 점", "assets": [
    {"name": "CartChecker_v3.5.zip", "browser_download_url": "https://github.com/x/y/releases/download/v3.5/CartChecker_v3.5.zip",
     "size": len(good), "digest": "sha256:" + sha}]}
served = {}
def fake_get(url, timeout=8.0):
    if url.startswith("https://api.github.com/"):
        return json.dumps(served["rel"]).encode()
    return served["zip"]
real_get = updater._get
updater._get = fake_get

# ①
served.update(rel=REL, zip=good)
info = updater.check("3.4", "x/y")
check(info and info["version"] == "3.5" and info["sha256"] == sha, f"3.4 → 3.5 새 버전 ({info and info['version']})")
check(updater.check("3.5", "x/y") is None and updater.check("3.10", "x/y") is None, "같거나 높은 버전이면 없음(3.10 > 3.5)")
check(updater.check("3.4", "") is None, "저장소 미설정 → 확인 안 함")
served["rel"] = {**REL, "prerelease": True}
check(updater.check("3.4", "x/y") is None, "사전 배포는 무시")
served["rel"] = {**REL, "assets": []}
check(updater.check("3.4", "x/y") is None, "zip 없으면 무시")
served["rel"] = {**REL, "assets": [{**REL["assets"][0], "digest": None},
                                   {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/x/y/SHA256SUMS.txt"}]}
served["zip"] = f"{sha}  CartChecker_v3.5.zip\n".encode()
info2 = updater.check("3.4", "x/y")
check(info2 and info2["sha256"] == sha, "digest 가 없으면 SHA256SUMS.txt 사용")

# ②
updater._get = real_get
for bad in ("http://github.com/a", "https://evil.example/x.zip", "https://github.com.evil.example/x"):
    try:
        updater._get(bad); check(False, f"거절 {bad}")
    except ValueError:
        check(True, f"거절 {bad}")
updater._get = fake_get

# ③
served["zip"] = good
new_dir = updater.download(info)
check((new_dir / "CartChecker.exe").read_bytes() == b"NEW", f"풀기 → {new_dir.name}")
try:
    updater.download({**info, "sha256": "0" * 64}); check(False, "SHA-256 다르면 거절")
except RuntimeError:
    check(True, "SHA-256 다르면 거절")

# ④
evil = make_zip({"../evil.txt": b"x", "a/CartChecker.exe": b"x"})
try:
    updater.download({**info, "sha256": hashlib.sha256(evil).hexdigest()} | {"url": info["url"]}) if not served.update(zip=evil) else None
    check(False, "폴더 밖 경로 거절")
except RuntimeError:
    check(True, "폴더 밖 경로 거절")

# ⑤ apply — 별도 프로세스가 apply 하고 끝나면 덮어쓰기
served["zip"] = good
new_dir = updater.download(info)
dst = Path(tempfile.mkdtemp(prefix="cc_install_"))
(dst / "_internal").mkdir()
(dst / "_internal" / "old.dll").write_bytes(b"old")
(dst / "CartChecker.exe").write_bytes(b"OLD")
(dst / "내 메모.txt").write_text("keep", encoding="utf-8")
shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "hostname.exe"), new_dir / "CartChecker.exe")  # 실행해도 무해
code = ("import sys; sys.path.insert(0, %r); from pathlib import Path; from core import updater; "
        "updater.apply(Path(%r), Path(%r))") % (str(Path(__file__).resolve().parent.parent), str(new_dir), str(dst))
subprocess.run([sys.executable, "-c", code], check=True)
log = new_dir.parent / "update.log"
t = time.time()
while not log.exists() and time.time() - t < 40:
    time.sleep(0.5)
check(log.exists(), "덮어쓰기 스크립트 끝남")
check((dst / "_internal" / "lib.dll").read_bytes() == b"newlib" and not (dst / "_internal" / "old.dll").exists(), "_internal 은 새 것과 같게")
check((dst / "CartChecker.exe").read_bytes() != b"OLD", "exe 교체")
check((dst / "내 메모.txt").exists(), "사용자 파일은 그대로")

print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
