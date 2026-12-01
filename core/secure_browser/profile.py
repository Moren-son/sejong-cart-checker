"""
브라우저 프로필(로그인 쿠키가 들어있는 폴더) 관리
"""
from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path

from . import login_store
from .paths import EPHEMERAL_PREFIX, LEGACY_PROFILE, PERSIST_PROFILE, PROFILE_ROOT


def _migrate_legacy():
    if LEGACY_PROFILE.exists() and not PERSIST_PROFILE.exists():
        PROFILE_ROOT.mkdir(parents=True, exist_ok=True)
        try:
            LEGACY_PROFILE.rename(PERSIST_PROFILE)
        except OSError:
            pass


def _mark(p: Path):
    (p / ".cartchecker_created").write_text(str(int(time.time())), encoding="utf-8")


def _created(p: Path) -> float:
    try:
        return float((p / ".cartchecker_created").read_text())
    except Exception:
        return p.stat().st_mtime if p.exists() else time.time()


def new_profile(keep_login: bool, max_age_days: int) -> tuple[Path, bool]:
    """(프로필 경로, 임시여부)"""
    PROFILE_ROOT.mkdir(parents=True, exist_ok=True)
    if keep_login:
        _migrate_legacy()
        if PERSIST_PROFILE.exists() and max_age_days and \
                time.time() - _created(PERSIST_PROFILE) > max_age_days * 86400:
            wipe(PERSIST_PROFILE)                       # 오래된 로그인 자동 만료
            login_store.forget()
        new = not PERSIST_PROFILE.exists()
        PERSIST_PROFILE.mkdir(parents=True, exist_ok=True)
        if new:
            _mark(PERSIST_PROFILE)
        return PERSIST_PROFILE, False
    login_store.forget()                                # 공용 PC 모드: 저장된 로그인도 남기지 않음
    p = PROFILE_ROOT / f"{EPHEMERAL_PREFIX}{uuid.uuid4().hex[:12]}"
    p.mkdir(parents=True)
    _mark(p)
    return p, True


def _inside_root(p: Path) -> bool:
    """지워도 되는 프로필인지: PROFILE_ROOT 바로 아래의 'default' 또는 'tmp-…' 폴더(링크·정션 아님).
    resolve() 대신 프로그램이 만든 경로 그대로 비교 — AppData 가 가상화·리디렉션된 PC에서
    resolve 결과가 폴더마다 달라지는 문제를 피함."""
    try:
        if p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()):
            return False
        parent = os.path.normcase(os.path.abspath(p.parent))
        root = os.path.normcase(os.path.abspath(PROFILE_ROOT))
        return parent == root and (p.name == PERSIST_PROFILE.name or p.name.startswith(EPHEMERAL_PREFIX))
    except OSError:
        return False


def wipe(p: Path, retries: int = 10):
    """프로필 삭제. 브라우저가 파일을 잡고 있으면 잠시 재시도."""
    p = Path(p)
    if not p.exists() or not _inside_root(p):
        return
    for _ in range(retries):
        shutil.rmtree(p, ignore_errors=True)
        if not p.exists():
            return
        time.sleep(0.5)


def cleanup_stale(active: Path | None = None):
    """비정상 종료로 남은 임시 프로필 정리"""
    if not PROFILE_ROOT.exists():
        return
    for p in PROFILE_ROOT.glob(f"{EPHEMERAL_PREFIX}*"):
        if active and p.resolve() == Path(active).resolve():
            continue
        wipe(p, retries=1)


def wipe_all():
    for p in [PERSIST_PROFILE, LEGACY_PROFILE, *PROFILE_ROOT.glob(f"{EPHEMERAL_PREFIX}*")] if PROFILE_ROOT.exists() else [LEGACY_PROFILE]:
        if p == LEGACY_PROFILE:
            shutil.rmtree(p, ignore_errors=True)
        else:
            wipe(p)
