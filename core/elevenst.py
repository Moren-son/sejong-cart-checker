"""
elevenst.py
11번가 장바구니 읽기 / 선택 — 대조 전용 브라우저(CDP)에서만 동작 (평소 브라우저 확장은 지마켓 전용)

화면에서 하는 일은 assets/elevenst.js (읽기·체크박스 누르기만). 해석은 여기서 한다.
11번가 화면 구조는 아직 실제 장바구니로 다시 확인하지 않았다 → 못 읽으면 진단 파일(구조만, 내용 없음)을 남긴다.
"""

from __future__ import annotations

import json
import re
import time

from .secure_browser import BrowserError, LOG_DIR, connect_page
from .models import CartItem

LABEL = "11번가"
CART_URL = "https://buy.11st.co.kr/cart/CartAction.tmall?method=getCartList"
HOST = "11st.co.kr"
CART_HOST = "buy.11st.co.kr"          # 장바구니 탭을 찾는 주소 조각(시험 때 바꿈)


class NeedLogin(BrowserError):
    pass


def _login_url(url: str) -> bool:
    return "login" in url.lower() or "signin" in url.lower()


def _on_cart(url: str) -> bool:
    u = url.lower()
    return "11st.co.kr" in u and "cart" in u and "estimate" not in u


def cart_js() -> str:
    from .excel_io import resource_path
    return resource_path("assets/elevenst.js").read_text(encoding="utf-8")


class _Page:
    def __init__(self, target):
        if getattr(target, "via_extension", False):
            raise BrowserError("11번가는 대조 전용 브라우저에서만 돼요. [브라우저 열기]를 눌러 주세요.")
        port = target if isinstance(target, int) else target.port
        self.cdp, self.tab = connect_page(port, CART_HOST, CART_URL)
        self.js = cart_js()

    def open(self, reload: bool):
        if reload or not _on_cart(self.tab.get("url", "")):
            self.cdp.call("Page.enable")
            self.cdp.call("Page.navigate", {"url": CART_URL})
            time.sleep(1.5)

    def call(self, fn: str, *args, timeout: float = 60.0):
        expr = "(() => {\n" + self.js + "\n;return globalThis.__cc11[%s](...%s);\n})()" % (json.dumps(fn), json.dumps(list(args)))
        return self.cdp.evaluate(expr, await_promise=True, timeout=timeout)

    def front(self):
        try:
            self.cdp.call("Page.bringToFront", timeout=5)
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cdp.close()


# ──────────────────────────────────────────────
# 해석
# ──────────────────────────────────────────────
def parse_ship(text: str) -> int:
    t = (text or "").replace(" ", "")
    m = re.findall(r"([\d,]+)원", t)
    return int(m[-1].replace(",", "")) if m else 0


def parse_extract(raw: dict) -> list[CartItem]:
    groups = raw.get("groups") or {}
    out: list[CartItem] = []
    last_name: dict[str, str] = {}
    for r in raw.get("items") or []:
        gid = r.get("group") or ""
        g = groups.get(gid) or {}
        name = (r.get("name") or "").strip() or last_name.get(gid, "")
        if r.get("name"):
            last_name[gid] = r["name"].strip()
        prices = [int(p) for p in (r.get("prices") or []) if p]
        total = prices[-1] if prices else 0
        avail = not r.get("disabled")
        out.append(CartItem(
            uid=str(r["uid"]), seller=g.get("seller", ""), name=name or "(이름 없음)", option=r.get("option") or "",
            qty=int(r.get("qty") or 1), list_total=prices[0] if prices else 0, total=total,
            ship_fee=parse_ship(g.get("ship", "")), free_over=int(g.get("freeOver") or 0),
            available=avail, status=r.get("status") or ("" if avail else "주문 불가"),
            checked=bool(r.get("checked")), group=gid,
        ))
    return out


# ──────────────────────────────────────────────
# 읽기 / 체크
# ──────────────────────────────────────────────
def _wait_loaded(pg, progress=None, timeout: float = 40.0) -> dict:
    end = time.time() + timeout
    last, stable, st = None, 0, {}
    while time.time() < end:
        st = pg.call("state") or {}
        if _login_url(st.get("url", "")):
            raise NeedLogin("11번가 로그인이 필요해요. 열린 브라우저 창에서 로그인한 뒤 다시 눌러 주세요.")
        if st.get("empty") and not st.get("rows"):
            return st
        if st.get("rows") and st["rows"] == last:
            stable += 1
            if stable >= 3:
                return st
        else:
            stable = 0
        last = st.get("rows")
        if progress:
            progress(f"11번가 장바구니 불러오는 중… ({st.get('rows') or 0})")
        pg.call("scrollBottom")
        time.sleep(0.5)
    return st


def save_diag(pg, why: str) -> str:
    """구조 진단(상품명·가격·개인정보 없음)을 로그 폴더에 저장 → [문제 신고] 묶음에 들어감"""
    try:
        d = pg.call("diag") or {}
        d["why"] = why
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        p = LOG_DIR / time.strftime("getCart_11st_%Y%m%d_%H%M%S.json")
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        return str(p)
    except Exception:
        return ""


def read_cart(target, progress=None, reload: bool = True) -> tuple[list[CartItem], dict]:
    with _Page(target) as pg:
        pg.open(reload)
        st = _wait_loaded(pg, progress)
        if not st.get("rows"):
            if st.get("empty"):
                return [], st
            save_diag(pg, "no_rows")
            raise BrowserError("11번가 장바구니에서 상품을 찾지 못했어요. 장바구니 화면이 열렸는지 확인해 주세요.\n"
                               "계속 안 되면 [문제 신고]를 눌러 보고 파일을 보내 주세요(화면 구조 정보가 함께 들어가요).")
        pg.call("scrollTop")
        raw = pg.call("extract") or {}
        items = parse_extract(raw)
        if items and sum(1 for c in items if c.total == 0 or c.name == "(이름 없음)") > len(items) // 2:
            save_diag(pg, "bad_parse")
    st["parsed"] = len(items)
    return items, st


def select_items(target, uids: list[str]) -> dict:
    with _Page(target) as pg:
        res = pg.call("select", uids, timeout=120) or {}
        res["summary"] = pg.call("summary")
        raw = pg.call("extract") or {}
        res["items"] = parse_extract(raw)
        res["groups"] = {}                 # 11번가 판매자 요약 상자는 아직 읽지 않음 → 전체 금액으로만 확인
        if res.get("missing"):
            save_diag(pg, "select_missing")
        pg.front()
    return res


def open_estimate(target) -> bool:
    with _Page(target) as pg:
        return bool(pg.call("estimate"))


def save_diagnostics(target):
    from pathlib import Path
    with _Page(target) as pg:
        pg.open(False)
        p = save_diag(pg, "manual")
    if not p:
        raise BrowserError("진단 파일을 만들지 못했어요.")
    return Path(p)
