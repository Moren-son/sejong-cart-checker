"""
memory.py
사용자가 표에서 직접 고친 매칭을 기억 → 다음 대조 때 먼저 반영

  · [상품 바꾸기]로 고른 상품      → '맞음'으로 기억 (다음엔 점수 0.98로 바로 매칭)
  · 바꾸기 전 자동 매칭 / [매칭 해제] → '아님'으로 기억 (다음엔 그 상품을 후보에서 뺌)

저장: %LOCALAPPDATA%\\CartChecker\\match_memory.json  (이 PC · 이 윈도우 계정 전용)
품명만 저장하고 금액·판매자·로그인 정보는 저장하지 않음. 파일이 깨져도 프로그램은 그대로 동작.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from .matcher import _score, normalize
from .models import CartItem

MAX_KEYS = 3000          # 엑셀 품명 수 상한(오래 안 쓴 것부터 정리)
FUZZY = 0.92             # 장바구니 상품명이 조금 바뀌어도(판매자 수정) 같은 상품으로 봄


def default_path() -> Path:
    from .secure_browser.paths import APP_DIR
    return APP_DIR / "match_memory.json"


class MatchMemory:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else default_path()
        self.pairs: dict[str, dict] = {}       # 엑셀 품명(정리) → {"ok": {상품명: 시각}, "no": {상품명: 시각}}
        self._load()

    # ── 저장/불러오기
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("pairs"), dict):
                self.pairs = {k: v for k, v in d["pairs"].items()
                              if isinstance(v, dict) and isinstance(v.get("ok", {}), dict) and isinstance(v.get("no", {}), dict)}
        except Exception:
            self.pairs = {}

    def save(self):
        if len(self.pairs) > MAX_KEYS:
            last = lambda v: max([*v.get("ok", {}).values(), *v.get("no", {}).values(), 0])
            keep = sorted(self.pairs.items(), key=lambda kv: -last(kv[1]))[:MAX_KEYS]
            self.pairs = dict(keep)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "pairs": self.pairs}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def clear(self):
        self.pairs = {}
        try:
            self.path.unlink(missing_ok=True)
        except Exception:
            pass

    def __len__(self) -> int:
        return sum(len(v.get("ok", {})) for v in self.pairs.values())

    # ── 조회
    @staticmethod
    def _keys(excel_name: str, c: CartItem) -> tuple[str, str]:
        return normalize(excel_name), normalize(c.name)

    @staticmethod
    def _same(saved: str, cur: str) -> bool:
        return saved == cur or (min(_score(saved, cur), _score(cur, saved)) >= FUZZY)

    def lookup(self, excel_name: str, c: CartItem) -> str | None:
        """'ok' = 예전에 직접 고른 상품 / 'no' = 예전에 아니라고 한 상품 / None = 기억 없음"""
        ek, ck = self._keys(excel_name, c)
        v = self.pairs.get(ek)
        if not ek or not ck or not v:
            return None
        if any(self._same(s, ck) for s in v.get("ok", {})):
            return "ok"
        if any(self._same(s, ck) for s in v.get("no", {})):
            return "no"
        return None

    # ── 기억
    def _put(self, excel_name: str, c: CartItem, kind: str):
        ek, ck = self._keys(excel_name, c)
        if not ek or not ck:
            return
        v = self.pairs.setdefault(ek, {"ok": {}, "no": {}})
        other = "no" if kind == "ok" else "ok"
        for s in [s for s in v.setdefault(other, {}) if self._same(s, ck)]:
            del v[other][s]
        v.setdefault(kind, {})[ck] = int(time.time())

    def remember(self, excel_name: str, c: CartItem):
        self._put(excel_name, c, "ok")

    def reject(self, excel_name: str, c: CartItem):
        self._put(excel_name, c, "no")
