"""
gmarket.py
지마켓 장바구니 읽기 / 선택

화면 구조(2026-10 실측, 장바구니 156개로 검증):
  * 상품 한 줄 = <li> 안의 체크박스 input.input__checkbox (id = 장바구니 고유번호)
  * 판매자 묶음 = 바깥 <li> 안의 체크박스 id="Seller_..."
  * 상품 텍스트:  상품명:\n이름\n옵션선택 정보\n옵션…\n상품수량 … 상품 금액 :\n정가원\n할인가원\n상품 삭제
  * 같은 상품의 옵션만 다른 두 번째 줄에는 '상품명:'이 없다 → 바로 위 줄 이름 상속
  * 표시 금액은 '줄 합계'(단가×수량)이다.  정가와 할인가가 둘 다 있으면 마지막 값이 최종가.
JS는 원문 텍스트만 가져오고, 해석은 파이썬에서 한다(테스트 가능하도록).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .secure_browser import CDP, BrowserError, LOG_DIR, connect_page
from .models import CartItem

CART_URL = "https://cart.gmarket.co.kr/ko/pc/cart/"
HOST = "cart.gmarket.co.kr"
API_GET_CART = "/api/cart/getCart"


class NeedLogin(BrowserError):
    pass


# ──────────────────────────────────────────────
# 페이지 연결: 평소 브라우저(확장) 또는 전용 브라우저(CDP) — 화면에서 하는 일은 둘 다 extension/cart.js
# ──────────────────────────────────────────────
def cart_js() -> str:
    from .excel_io import resource_path
    return resource_path("extension/cart.js").read_text(encoding="utf-8")


def _login_url(url: str) -> bool:
    return "signin" in url or "login" in url


class _CdpPage:
    """전용 브라우저(또는 디버그 모드로 띄운 크롬): CDP로 cart.js 를 실행"""
    def __init__(self, port: int):
        self.cdp, _ = connect_page(port, HOST, CART_URL)
        self.js = cart_js()

    def open(self, reload: bool):
        if reload:
            self.cdp.call("Page.enable")
            self.cdp.call("Page.navigate", {"url": CART_URL})
            time.sleep(1.0)

    def call(self, fn: str, *args, timeout: float = 60.0):
        expr = "(() => {\n" + self.js + "\n;return globalThis.__cc[%s](...%s);\n})()" % (json.dumps(fn), json.dumps(list(args)))
        return self.cdp.evaluate(expr, await_promise=True, timeout=timeout)

    def front(self):
        try:
            self.cdp.call("Page.bringToFront", timeout=5)
        except Exception:
            pass

    def close(self):
        self.cdp.close()


class _ExtPage:
    """평소 쓰는 엣지·크롬(확장 프로그램): 이미 로그인된 장바구니 탭에서 cart.js 실행"""
    def __init__(self):
        from .secure_browser import bridge
        self.b = bridge.get()

    def _err(self, e):
        msg = str(e)
        if msg.startswith("not_cart:"):
            url = msg.split(":", 1)[1]
            if _login_url(url):
                return NeedLogin("지마켓 로그인이 필요해요. 평소 쓰는 브라우저의 지마켓 창에서 로그인한 뒤 다시 눌러 주세요.")
            return BrowserError("장바구니 탭이 다른 화면으로 바뀌었어요. 다시 눌러 주세요.")
        if msg == "no_cart_tab":
            return BrowserError("장바구니 탭을 찾지 못했어요. 다시 눌러 주세요.")
        return e

    def open(self, reload: bool):
        from .secure_browser.bridge import ExtError
        try:
            info = self.b.call("open", timeout=45, reload=reload) or {}
        except ExtError as e:
            raise self._err(e)
        if _login_url(info.get("url", "")):
            raise NeedLogin("지마켓 로그인이 필요해요. 평소 쓰는 브라우저에 열린 지마켓 창에서 로그인한 뒤 다시 눌러 주세요.")

    def call(self, fn: str, *args, timeout: float = 60.0):
        from .secure_browser.bridge import ExtError
        try:
            return self.b.call("call", timeout=timeout, fn=fn, args=list(args))
        except ExtError as e:
            raise self._err(e)

    def front(self):
        try:
            self.b.call("front", timeout=5)
        except Exception:
            pass

    def close(self):
        pass


class _page:
    """with _page(target) as pg: — target = 확장 세션(ExtSession) 또는 CDP 포트(int)/BrowserSession"""
    def __init__(self, target):
        self.target = target

    def __enter__(self):
        t = self.target
        if getattr(t, "via_extension", False):
            self.pg = _ExtPage()
        else:
            self.pg = _CdpPage(t if isinstance(t, int) else t.port)
        return self.pg

    def __exit__(self, *a):
        self.pg.close()


# ──────────────────────────────────────────────
# 텍스트 해석 (파이썬)
# ──────────────────────────────────────────────
_WON = re.compile(r"^([\d,]+)\s*원$")


def _lines(text: str) -> list[str]:
    return [l.strip() for l in (text or "").split("\n") if l.strip()]


def parse_item_text(text: str) -> dict:
    ls = _lines(text)
    name, option, prices = "", [], []
    unavailable = ""
    i = 0
    while i < len(ls):
        l = ls[i]
        if l == "상품명:" and i + 1 < len(ls):
            name = ls[i + 1]
            i += 2
            continue
        if l == "옵션선택 정보":
            j = i + 1
            while j < len(ls) and ls[j] not in ("상품수량", "상품 금액 :") and "주문할 수 없습니다" not in ls[j]:
                option.append(ls[j])
                j += 1
            i = j
            continue
        if l.startswith("상품 금액"):
            j = i + 1
            while j < len(ls) and ls[j] != "상품 삭제":
                m = _WON.match(ls[j])
                if m:
                    prices.append(int(m.group(1).replace(",", "")))
                j += 1
            i = j
            continue
        if "주문할 수 없습니다" in l:
            unavailable = l
        i += 1
    return {
        "name": name,
        "option": " / ".join(option),
        "list_total": prices[0] if prices else 0,
        "total": prices[-1] if prices else 0,
        "unavailable": unavailable,
    }


_GSUM = re.compile(r"상품금액\s*([\d,]+)\s*원.*?할인금액\s*[-−]?\s*([\d,]+)\s*원.*?배송비\s*(무료|[\d,]+\s*원).*?주문금액\s*([\d,]+)\s*원")


def parse_group_summary(text: str) -> dict:
    """판매자 묶음 아래 요약 상자: 상품금액 29,960원 − 할인금액 0원 + 배송비 3,000원 = 주문금액 32,960원
    (체크된 상품 기준으로 지마켓이 계산한 '최종' 금액). 없으면 {}"""
    m = _GSUM.search(" ".join(_lines(text)))
    if not m:
        return {}
    n = lambda s: int(re.sub(r"[^\d]", "", s) or 0)
    return {"goods": n(m.group(1)), "discount": n(m.group(2)), "ship": 0 if m.group(3) == "무료" else n(m.group(3)),
            "order": n(m.group(4))}


def parse_group_text(text: str) -> dict:
    """판매자명, 묶음 배송비, 무료배송 조건"""
    ls = _lines(text)
    seller = ls[0] if ls else ""
    fee, free_over = 0, 0
    for l in ls:
        if not l.startswith("배송비") or "주문금액" in l:
            continue
        body = l[3:]
        m = re.search(r"([\d,]+)원 이상 구매 시 무료", body)
        if m:
            free_over = max(free_over, int(m.group(1).replace(",", "")))
            body = body[m.end():]
        if "무료배송" in body:
            continue
        m2 = re.findall(r"([\d,]+)원", body)
        if m2:
            fee = max(fee, int(m2[-1].replace(",", "")))
    return {"seller": seller, "ship_fee": fee, "free_over": free_over}


def parse_extract(raw: dict) -> list[CartItem]:
    groups = {gid: parse_group_text(t) for gid, t in (raw.get("groups") or {}).items()}
    items: list[CartItem] = []
    last_name_by_group: dict[str, str] = {}
    for r in raw.get("items", []):
        p = parse_item_text(r.get("text", ""))
        gid = r.get("group", "")
        name = p["name"] or last_name_by_group.get(gid, "")
        if p["name"]:
            last_name_by_group[gid] = p["name"]
        try:
            qty = int(re.sub(r"[^\d]", "", str(r.get("qty") or "")) or 1)
        except ValueError:
            qty = 1
        g = groups.get(gid, {"seller": "", "ship_fee": 0, "free_over": 0})
        avail = not p["unavailable"] and not r.get("disabled")
        items.append(CartItem(
            uid=r["uid"], seller=g["seller"], name=name or "(이름 없음)", option=p["option"],
            qty=qty, list_total=p["list_total"], total=p["total"],
            ship_fee=g["ship_fee"], free_over=g["free_over"],
            available=avail, status=p["unavailable"] or ("" if avail else "주문 불가"),
            checked=bool(r.get("checked")), group=gid,
        ))
    return items


# ──────────────────────────────────────────────
# 장바구니 읽기
# ──────────────────────────────────────────────
def _wait_loaded(pg, progress=None, timeout: float = 40.0) -> dict:
    """상품 줄 수가 상단 '전체 N'과 같아지고 3회 연속 변하지 않을 때까지 대기"""
    end = time.time() + timeout
    last, stable = None, 0
    st = {}
    while time.time() < end:
        st = pg.call("state") or {}
        if _login_url(st.get("url", "")):
            raise NeedLogin("지마켓 로그인이 필요해요. 열린 브라우저 창에서 로그인해 주세요.")
        if st.get("empty") and st.get("header") == 0:
            return st
        key = (st.get("header"), st.get("rows"))
        if st.get("rows") and key == last:
            stable += 1
            if stable >= 3 and (st.get("header") is None or st["rows"] >= st["header"]):
                return st
            # 전체 개수에 못 미쳐도 오래 변화 없으면 진행
            if stable >= 10:
                return st
        else:
            stable = 0
        last = key
        if progress:
            progress(f"장바구니 불러오는 중… ({st.get('rows') or 0}/{st.get('header') or '?'})")
        # 지연 로딩 대비 스크롤
        pg.call("scrollBottom")
        time.sleep(0.5)
    if not st.get("rows"):
        raise BrowserError("장바구니를 불러오지 못했어요. 브라우저에서 장바구니 화면이 열렸는지 확인해 주세요.")
    return st


def read_cart(target, progress=None, reload: bool = True) -> tuple[list[CartItem], dict]:
    """target: 확장 세션(평소 브라우저) 또는 전용 브라우저 포트/세션"""
    with _page(target) as pg:
        pg.open(reload)
        st = _wait_loaded(pg, progress)
        if st.get("empty"):
            if st.get("loginLink"):
                raise NeedLogin("지마켓 로그인이 필요해요. 열린 브라우저 창에서 로그인한 뒤 다시 눌러 주세요.")
            return [], st
        pg.call("scrollTop")
        raw = pg.call("extract") or {}
    items = parse_extract(raw)
    st["parsed"] = len(items)
    return items, st


def select_items(target, uids: list[str]) -> dict:
    """체크 후 화면을 다시 읽는다: 체크 상태에 따라 바뀐 판매자 배송비(items)와 총 결제금액(summary)"""
    with _page(target) as pg:
        res = pg.call("select", uids, timeout=120) or {}
        res["summary"] = pg.call("summary")
        raw = pg.call("extract") or {}
        res["items"] = parse_extract(raw)
        # 판매자 묶음별 최종 금액(상품금액 - 할인금액 + 배송비 = 주문금액) — 체크한 상태 기준
        res["groups"] = {gid: {**parse_group_text(t), **parse_group_summary(t)}
                         for gid, t in (raw.get("groups") or {}).items()}
        pg.front()                                      # 끝나면 장바구니 탭을 앞으로(결과를 바로 확인)
    return res


def refresh_cart_info(results, fresh: list[CartItem]) -> int:
    """체크 후 다시 읽은 장바구니 정보(배송비·무료 조건·수량·금액)를 대조 결과에 반영. 갱신한 줄 수 반환"""
    from .models import sync_bundle
    by_uid = {c.uid: c for c in fresh}
    keys = ("ship_fee", "free_over", "qty", "total", "list_total", "available", "status", "checked", "group")
    n = 0
    seen = set()
    for r in results:
        c = r.cart
        if c is None or id(c) in seen:
            continue
        if c.parts:                                     # 옵션 묶음: 줄마다 갱신한 뒤 합계 다시 계산
            if not all(p.uid in by_uid for p in c.parts):
                continue
            seen.add(id(c))
            for p in c.parts:
                for k in keys:
                    setattr(p, k, getattr(by_uid[p.uid], k))
            sync_bundle(c)
            n += 1
            continue
        if c.uid not in by_uid:
            continue
        seen.add(id(c))
        f = by_uid[c.uid]
        for k in keys:
            setattr(c, k, getattr(f, k))
        n += 1
    return n


def open_estimate(target) -> bool:
    with _page(target) as pg:
        return bool(pg.call("estimate"))


# ──────────────────────────────────────────────
# 진단 파일 (개인정보 제거)
# ──────────────────────────────────────────────
_PII = re.compile(r"(address|receiver|zip|phone|tel|mobile|email|buyer|member|user|custom)", re.I)


def _redact(o):
    if isinstance(o, dict):
        return {k: ("***" if _PII.search(k) else _redact(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [_redact(v) for v in o]
    return o


def save_diagnostics(target) -> Path:
    """장바구니를 새로 열면서 getCart 응답을 잡아 개인정보 항목을 지운 뒤 저장. 전용 브라우저(CDP)에서만 됨
    (다음 버전에서 화면 대신 데이터를 직접 읽도록 개선할 때 사용)"""
    if getattr(target, "via_extension", False):
        raise BrowserError("진단 파일은 전용 브라우저에서만 만들 수 있어요. ⋯ 메뉴 → [브라우저 열기]로 연 창에서 다시 해 주세요.")
    port = target if isinstance(target, int) else target.port
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    cdp, _ = connect_page(port, HOST, CART_URL)
    body = None
    with cdp:
        cdp.call("Network.enable")
        cdp.call("Page.navigate", {"url": CART_URL})
        rid = None
        end = time.time() + 20
        while time.time() < end and body is None:
            cdp.pump(0.5)
            while cdp.events:
                ev = cdp.events.popleft()
                if ev["method"] == "Network.responseReceived" and API_GET_CART in ev["params"]["response"]["url"]:
                    rid = ev["params"]["requestId"]
                elif ev["method"] == "Network.loadingFinished" and rid and ev["params"]["requestId"] == rid:
                    body = cdp.call("Network.getResponseBody", {"requestId": rid}).get("body")
        cdp.call("Network.disable")
    out = LOG_DIR / time.strftime("getCart_%Y%m%d_%H%M%S.json")
    data = _redact(json.loads(body)) if body else {"error": "getCart 응답을 찾지 못함"}
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
