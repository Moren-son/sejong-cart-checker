"""
updater.py — 자동 업데이트 (개발 PC가 꺼져 있어도 됨)

흐름
  개발자: 코드 고침 → app.py 의 VERSION 올림 → GitHub 에 push
  GitHub Actions(.github/workflows/release.yml): 클라우드 윈도우 PC에서 exe 빌드 → Release 에 zip 올림
  사용자 PC(이 파일): 프로그램을 켤 때 GitHub 의 최신 Release 확인 → 새 버전이면 물어보고
                      zip 받기 → SHA-256 확인 → 프로그램이 닫힌 뒤 같은 폴더에 덮어쓰기 → 다시 실행

설정: UPDATE_REPO = "GitHub계정/저장소" (비워 두면 업데이트 확인 안 함)
  · 저장소가 공개(public)여야 로그인 없이 Release 를 받을 수 있음
    (코드를 비공개로 두려면: 비공개 저장소에서 빌드하고 공개 '배포 전용' 저장소에 올리도록 release.yml 의 RELEASE_REPO 설정)
지키는 것
  · github.com / api.github.com / objects.githubusercontent.com 에서만 받음(HTTPS)
  · Release 에 적힌 SHA-256 과 다르면 설치하지 않음
  · 사용자 데이터(%LOCALAPPDATA%\\CartChecker: 로그인·매칭 기억·동의어)는 건드리지 않음
  · 개발 중(파이썬으로 실행)에는 확인만 하고 설치하지 않음
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

UPDATE_REPO = "Moren-son/sejong-cart-checker"   # 공개 저장소(Release 를 로그인 없이 받음)
ASSET_RE = re.compile(r"^CartChecker_v[\d.]+\.zip$")
TRUSTED = ("github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
UA = {"User-Agent": "CartChecker-updater", "Accept": "application/vnd.github+json"}


def parse_ver(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def _get(url: str, timeout: float = 8.0) -> bytes:
    if urlparse(url).hostname not in TRUSTED or not url.startswith("https://"):
        raise ValueError(f"믿을 수 없는 주소: {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        if urlparse(r.geturl()).hostname not in TRUSTED:            # 다른 곳으로 넘겨지면 거절
            raise ValueError("믿을 수 없는 주소로 넘겨짐")
        return r.read()


def check(current: str, repo: str | None = None) -> dict | None:
    """새 버전이 있으면 {version, url, sha256, notes, size}, 없거나 확인 실패면 None"""
    repo = repo if repo is not None else UPDATE_REPO
    if not repo:
        return None
    try:
        rel = json.loads(_get(f"https://api.github.com/repos/{repo}/releases/latest"))
    except Exception:
        return None                                                 # 인터넷이 없거나 GitHub 장애 → 조용히 넘어감
    ver = str(rel.get("tag_name", "")).lstrip("vV")
    if parse_ver(ver) <= parse_ver(current) or rel.get("draft") or rel.get("prerelease"):
        return None
    assets = rel.get("assets") or []
    z = next((a for a in assets if ASSET_RE.match(a.get("name", ""))), None)
    if z is None:
        return None
    sha = (z.get("digest") or "").removeprefix("sha256:")
    if not sha:                                                     # digest 가 없으면 SHA256SUMS.txt 에서
        sums = next((a for a in assets if a.get("name") == "SHA256SUMS.txt"), None)
        if sums is None:
            return None
        try:
            txt = _get(sums["browser_download_url"]).decode("utf-8", "replace")
        except Exception:
            return None
        m = re.search(r"([0-9a-fA-F]{64})\s+\*?" + re.escape(z["name"]), txt)
        if not m:
            return None
        sha = m.group(1)
    return {"version": ver, "url": z["browser_download_url"], "sha256": sha.lower(),
            "notes": (rel.get("body") or "").strip()[:1500], "size": int(z.get("size") or 0)}


def _work_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "CartChecker" / "update"
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)
    return base


def download(info: dict, progress=None) -> Path:
    """zip 받기 → SHA-256 확인 → 풀기. CartChecker.exe 가 들어 있는 폴더를 돌려줌"""
    work = _work_dir()
    if progress:
        progress(f"새 버전 {info['version']} 받는 중… ({info['size'] / 2**20:.0f}MB)")
    data = _get(info["url"], timeout=300)
    if hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise RuntimeError("받은 파일이 손상됐어요(확인값 불일치). 설치하지 않았어요. 나중에 다시 시도해 주세요.")
    zpath = work / "update.zip"
    zpath.write_bytes(data)
    out = work / "new"
    with zipfile.ZipFile(zpath) as zf:
        for n in zf.namelist():                                     # 폴더 밖으로 풀리는 경로 방지
            if n.startswith(("/", "\\")) or ".." in Path(n).parts:
                raise RuntimeError("업데이트 파일 구조가 이상해요. 설치하지 않았어요.")
        zf.extractall(out)
    exe = next(out.rglob("CartChecker.exe"), None)
    if exe is None:
        raise RuntimeError("업데이트 파일에 CartChecker.exe 가 없어요.")
    return exe.parent


def install_dir() -> Path | None:
    """exe 로 실행 중일 때만 설치 폴더. 개발 중(파이썬)이면 None"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


def apply(new_dir: Path, dst: Path) -> None:
    """이 프로그램이 끝나기를 기다렸다가 새 파일로 덮어쓰고 다시 실행하는 스크립트를 띄움(호출한 쪽은 바로 종료)"""
    log = new_dir.parent / "update.log"
    ps = f"""
$ErrorActionPreference = 'Continue'
$src = '{str(new_dir).replace("'", "''")}'
$dst = '{str(dst).replace("'", "''")}'
try {{ Wait-Process -Id {os.getpid()} -Timeout 60 -ErrorAction SilentlyContinue }} catch {{}}
Start-Sleep -Milliseconds 500
robocopy "$src\\_internal" "$dst\\_internal" /MIR /R:10 /W:1 /NFL /NDL /NJH /NJS | Out-Null
robocopy "$src" "$dst" /E /XD "$src\\_internal" /R:10 /W:1 /NFL /NDL /NJH /NJS | Out-Null
"done $LASTEXITCODE" | Out-File -FilePath '{str(log).replace("'", "''")}' -Encoding utf8
Start-Process -FilePath (Join-Path $dst 'CartChecker.exe') -ArgumentList '--updated'
"""
    script = new_dir.parent / "apply.ps1"
    script.write_text(ps, encoding="utf-8-sig")
    args = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    no_window, new_group, breakaway = 0x08000000, 0x00000200, 0x01000000
    try:        # 이 프로그램이 끝나도 계속 돌도록(작업 개체 밖으로)
        subprocess.Popen(args, creationflags=no_window | new_group | breakaway, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        subprocess.Popen(args, creationflags=no_window | new_group, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
