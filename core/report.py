"""
report.py
오류 기록 · 오류 보고 파일(zip) 만들기

  · 모든 오류(작업 실패, 예상 못 한 오류, 시작 실패)를 %LOCALAPPDATA%\\CartChecker\\logs\\errors.log 에 남김
  · [문제 신고] → 바탕화면에 '장바구니대조_오류보고_날짜.zip' 생성
      report.txt  : 버전, 윈도우·메모리·CPU, 브라우저 목록, AI 상태, 최근 작업 순서, 대조 결과 표
      errors.log  : 오류 기록(최근 것)
      getCart_*.json : 진단 파일(개인정보 항목 지운 것)이 있으면 최근 3개
  · 넣지 않는 것: 로그인 쿠키·브라우저 프로필·비밀번호. 윈도우 사용자 이름은 경로에서 ***로 가림
"""

from __future__ import annotations

import ctypes
import os
import platform
import re
import sys
import threading
import time
import traceback
import zipfile
from collections import deque
from pathlib import Path

REPORT_TO = "eduyeoseon@gmail.com"     # 오류 보고를 받을 주소(바꾸려면 여기만 수정)
MAX_LOG = 512 * 1024                   # errors.log 이 크기를 넘으면 앞부분을 잘라냄

VERSION = "?"                          # app.py가 시작할 때 채움
_trail: deque[str] = deque(maxlen=60)   # 최근 작업 순서
_lock = threading.Lock()


def log_dir() -> Path:
    from .secure_browser.paths import LOG_DIR
    return LOG_DIR


def error_log() -> Path:
    return log_dir() / "errors.log"


def _mask(text: str) -> str:
    """경로 속 윈도우 사용자 이름 가리기"""
    user = os.environ.get("USERNAME") or ""
    text = re.sub(r"(?i)([A-Z]:\\Users\\)[^\\/\s\"']+", r"\1***", text)
    text = re.sub(r"(?i)(/Users/|/home/)[^/\s\"']+", r"\1***", text)
    if len(user) >= 2:
        text = text.replace(user, "***")
    return text


def trail(msg: str):
    """최근 작업 순서 기록(보고 파일에 들어감)"""
    _trail.append(time.strftime("%H:%M:%S ") + msg)


def log_error(where: str, detail: str):
    """오류 한 건을 errors.log 에 덧붙임 — 여기서 실패해도 프로그램은 계속"""
    rec = f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} · v{VERSION} · {where}\n{_mask(detail).rstrip()}\n"
    trail(f"[오류] {where}: {_mask(detail).strip().splitlines()[-1][:120] if detail.strip() else ''}")
    try:
        with _lock:
            p = error_log()
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists() and p.stat().st_size > MAX_LOG:
                p.write_text(p.read_text(encoding="utf-8", errors="replace")[-MAX_LOG // 2:], encoding="utf-8")
            with open(p, "a", encoding="utf-8") as f:
                f.write(rec)
    except Exception:
        pass


def log_exception(where: str, exc: BaseException | None = None):
    detail = "".join(traceback.format_exception(exc)) if exc is not None else traceback.format_exc()
    log_error(where, detail)


# ── 이 PC 정보
def _ram_gb() -> str:
    try:
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong)] + \
                       [(f"x{i}", ctypes.c_ulonglong) for i in range(5)]
        m = MS(); m.dwLength = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return f"{m.total / 2**30:.1f}GB (사용 중 {m.dwMemoryLoad}%, 남은 {m.avail / 2**30:.1f}GB)"
    except Exception:
        return "?"


def _proc_mem() -> str:
    try:
        import ctypes.wintypes as w

        class PMC(ctypes.Structure):
            _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("peak", ctypes.c_size_t), ("ws", ctypes.c_size_t)] + \
                       [(f"x{i}", ctypes.c_size_t) for i in range(6)]
        k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p
        ps = ctypes.windll.psapi; ps.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), w.DWORD]
        p = PMC(); p.cb = ctypes.sizeof(p)
        ps.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(p), p.cb)
        return f"{p.ws / 2**20:.0f}MB (최고 {p.peak / 2**20:.0f}MB)"
    except Exception:
        return "?"


def desktop() -> Path:
    """바탕화면(OneDrive로 옮겨진 경우 포함)"""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    return Path.home() / "Desktop"


def system_info(version: str) -> list[str]:
    frozen = getattr(sys, "frozen", False)
    loc = Path(sys.executable if frozen else __file__).resolve()
    return [
        f"프로그램: 장바구니 대조 v{version} ({'exe' if frozen else '파이썬 실행'})",
        f"위치: {_mask(str(loc.parent))}",
        f"윈도우: {platform.platform()} · {platform.machine()}",
        f"메모리: {_ram_gb()} · 이 프로그램 {_proc_mem()}",
        f"CPU: {os.cpu_count()}개 · 파이썬 {platform.python_version()}",
        f"만든 시각: {time.strftime('%Y-%m-%d %H:%M:%S')}",
    ]


def make_report(version: str, sections: dict[str, list[str]] | None = None, out_dir: Path | None = None) -> Path:
    """오류 보고 zip을 만들어 경로를 돌려줌. sections: {제목: [줄, …]} — 프로그램 상태"""
    lines = ["장바구니 대조 — 오류 보고", "=" * 40, *system_info(version), ""]
    for title, body in (sections or {}).items():
        lines += [f"■ {title}", *[_mask(str(x)) for x in body], ""]
    lines += ["■ 최근 작업 순서", *(list(_trail) or ["(없음)"]), ""]
    out_dir = out_dir or desktop()
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        probe = out_dir / ".cc_write_test"
        probe.write_text("x"); probe.unlink()
    except Exception:
        out_dir = log_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("장바구니대조_오류보고_%Y%m%d_%H%M%S")
    out, n = out_dir / f"{stem}.zip", 1
    while out.exists():                   # 1초 안에 여러 번 만들어도 덮어쓰지 않음
        n += 1
        out = out_dir / f"{stem}_{n}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", "\n".join(lines))
        el = error_log()
        if el.exists():
            z.writestr("errors.log", el.read_text(encoding="utf-8", errors="replace")[-MAX_LOG:])
        else:
            z.writestr("errors.log", "(오류 기록 없음)\n")
        try:
            diags = sorted(log_dir().glob("getCart_*.json"), key=lambda p: p.stat().st_mtime)[-3:]
        except Exception:
            diags = []
        for p in diags:
            z.write(p, f"진단/{p.name}")
    return out


def mail_body(zip_name: str, version: str) -> str:
    return (f"장바구니 대조 v{version} 오류 보고입니다.\n\n"
            f"첨부: {zip_name}\n\n"
            "어떤 단계에서 무엇을 누르다가 문제가 생겼는지 적어 주세요:\n\n")


# ── 시작 단계(창이 뜨기 전) 오류: 윈도우 기본 알림창
def startup_failure(version: str, exc: BaseException):
    log_exception("프로그램 시작", exc)
    path = ""
    try:
        path = str(make_report(version, {"시작 실패": [repr(exc)]}))
    except Exception:
        pass
    msg = ("장바구니 대조를 시작하지 못했어요.\n\n"
           + (f"오류 보고 파일을 바탕화면에 만들었어요:\n{path}\n\n" if path else "")
           + f"이 파일을 {REPORT_TO} 로 보내 주세요.")
    try:
        ctypes.windll.user32.MessageBoxW(None, msg, "장바구니 대조", 0x10)
    except Exception:
        print(msg, file=sys.stderr)
