"""
settle.py
대조 결과 → 최종 결제 내역(엑셀 1번 시트에 쓰는 줄)

규칙
  * 구매 줄 = 사용자가 체크한(buy) + 장바구니 상품이 있고 + 주문 가능한 행
  * 금액 = 장바구니 상품 금액(배송비 제외).  여러 엑셀 줄이 한 장바구니 상품을 나눠 쓰면 수량 비율로 나눔
  * 수량 = 엑셀 수량이 장바구니와 맞으면(규격 'N개' 포함) 엑셀 수량, 다르면 장바구니 수량
  * 배송비 = 판매자 묶음마다 한 줄.  묶음 배송비가 있고, 무료 조건(N원 이상)을 못 채우면 부과
            → 그 판매자의 마지막 구매 줄 바로 아래에 '배송비' 줄로 넣음
  * 엑셀에 원래 있던 '배송비' 줄은 장바구니 배송비로 대체(1번 시트에서 빠짐)
  * 단가에 원 단위(1~9원)가 생기면: 수량 1, 단가 = 금액 = 총액, 규격에 "N개" (예: 1,097원×50개 → 50개, 1, 54,850)
  * 품의 초과: Settlement.over / over_reasons() — 비싸진 품목, 늘어난 배송비
  * 최종 결제금액 = 상품 합계 + 배송비 합계  (장바구니 화면의 '총 결제금액'과 비교)
  * 예산 여러 개(엑셀 여러 파일)를 한 번에 결제: 배송비는 판매자별로 전체 기준 한 번만,
    그 판매자 금액이 가장 큰 예산에 넣는다.  settle(..., source=파일) 로 예산별 몫을 구한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import CartItem, RowResult


@dataclass
class Line:
    name: str
    spec: str
    qty: int
    unit_name: str
    price: int
    amount: int
    purpose: str = ""
    kind: str = "item"          # item / ship
    excel_row: int = 0          # 0 = 프로그램이 만든 줄(배송비)
    note: str = ""
    excel_amount: int = 0       # 품의(엑셀) 금액 — 초과 확인용
    source: str = ""            # 예산(엑셀 파일)


def whole_price(spec: str, qty: int, amount: int) -> tuple[str, int, int, str]:
    """단가에 원 단위(1~9원)가 생기면 안 됨 → 수량 1, 단가 = 금액 = 총액, 규격에 'N개' 표시.
    예) 1,097원 × 50개 = 54,850원  →  규격 '50개', 수량 1, 단가 54,850, 금액 54,850
    반환: (규격, 수량, 단가, 비고)"""
    qty = qty or 1
    if qty > 1 and (amount % qty or (amount // qty) % 10):
        unit = f"{amount / qty:,.1f}".rstrip("0").rstrip(".")
        new_spec = f"{spec} x {qty}개" if spec else f"{qty}개"
        return new_spec, 1, amount, f"단가 {unit}원(원 단위) → {qty}개 묶어 수량 1"
    return spec, qty, amount // qty, ""


def has_won_digit(n: int) -> bool:
    return n % 10 != 0


@dataclass
class Settlement:
    lines: list[Line] = field(default_factory=list)
    goods: int = 0              # 상품 합계
    ship: int = 0               # 배송비 합계
    excel_total: int = 0        # 엑셀 원래 합계(배송비 줄 포함)
    excluded: list[RowResult] = field(default_factory=list)   # 구매하지 않는 엑셀 줄
    screen_pay: int | None = None   # 장바구니 화면의 총 결제금액(체크 후 읽은 값)

    @property
    def pay(self) -> int:
        return self.goods + self.ship

    @property
    def diff(self) -> int:
        """최종 결제금액 - 엑셀 합계"""
        return self.pay - self.excel_total

    @property
    def screen_diff(self) -> int | None:
        return None if self.screen_pay is None else self.screen_pay - self.pay

    @property
    def over(self) -> int:
        """품의(엑셀 합계)보다 초과한 금액 (0 = 초과 없음)"""
        return max(0, self.pay - self.excel_total)

    def over_reasons(self) -> list[str]:
        """초과 원인: 품의보다 비싸진 품목, 품의에 없던(늘어난) 배송비"""
        out = []
        for ln in self.lines:
            if ln.kind == "item" and ln.amount > ln.excel_amount:
                out.append(f"{ln.name}: 품의 {ln.excel_amount:,}원 → {ln.amount:,}원 (+{ln.amount - ln.excel_amount:,}원)")
        excel_ship = sum(r.excel.amount for r in self.excluded if r.excel.is_shipping)
        if self.ship > excel_ship:
            who = ", ".join(f"{ln.spec} {ln.amount:,}" for ln in self.lines if ln.kind == "ship")
            out.append(f"배송비: 품의 {excel_ship:,}원 → {self.ship:,}원 (+{self.ship - excel_ship:,}원) [{who}]")
        return out

    def won_digit_lines(self) -> list[Line]:
        """금액 자체에 원 단위가 있는 줄(묶어도 해결 안 됨 → 확인 필요)"""
        return [ln for ln in self.lines if has_won_digit(ln.amount)]


def is_bought(r: RowResult) -> bool:
    return bool(r.buy and r.cart and r.cart.available and not r.excel.is_shipping)


def seller_key(c: CartItem) -> str:
    return c.group or c.seller


def shipping_fee(items: list[CartItem]) -> int:
    """같은 판매자 묶음에서 실제로 내는 배송비"""
    fee = max((c.ship_fee for c in items), default=0)
    if not fee:
        return 0
    free_over = max((c.free_over for c in items), default=0)
    subtotal = sum(c.total for c in items)
    return 0 if free_over and subtotal >= free_over else fee


def _item_amounts(bought: list[RowResult]) -> dict[int, int]:
    """id(RowResult) → 배송비를 뺀 상품 금액.  한 장바구니 상품을 여러 줄이 나눠 쓰면 수량 비율로 배분"""
    by_uid: dict[str, list[RowResult]] = {}
    for r in bought:
        by_uid.setdefault(r.cart.uid, []).append(r)
    out: dict[int, int] = {}
    for rows in by_uid.values():
        c = rows[0].cart
        if len(rows) == 1:
            out[id(rows[0])] = c.total
            continue
        w = [max(1, x.excel.qty * x.excel.spec_count) for x in rows]
        acc = 0
        for k, x in enumerate(rows):
            share = c.total - acc if k == len(rows) - 1 else round(c.total * w[k] / sum(w))
            acc += share
            out[id(x)] = share
    return out


def _qty_for(r: RowResult, shared: bool) -> int:
    e, c = r.excel, r.cart
    if shared or c.qty in (e.qty, e.qty * e.spec_count):
        return e.qty or 1
    return c.qty or 1


def sources(results: list[RowResult]) -> list[str]:
    """예산(엑셀 파일) 목록 — 넣은 순서대로"""
    out: list[str] = []
    for r in results:
        if r.excel.source not in out:
            out.append(r.excel.source)
    return out


def settle(results: list[RowResult], screen_pay: int | None = None, source: str | None = None) -> Settlement:
    """source=None → 모든 예산 합계.  source=파일 → 그 예산 몫만.
    여러 예산을 한 번에 결제하므로 판매자 배송비는 전체 구매 기준으로 한 번 계산하고,
    그 판매자 상품 금액이 가장 큰 예산(같으면 먼저 넣은 예산)에 넣는다."""
    s = Settlement(excel_total=sum(r.excel.amount for r in results if source is None or r.excel.source == source),
                   screen_pay=screen_pay)
    bought = [r for r in results if is_bought(r)]
    amounts = _item_amounts(bought)
    uid_count: dict[str, int] = {}
    for r in bought:
        uid_count[r.cart.uid] = uid_count.get(r.cart.uid, 0) + 1

    # 판매자별 배송비 (같은 장바구니 상품은 한 번만, 모든 예산 합쳐서)
    groups: dict[str, dict[str, CartItem]] = {}
    for r in bought:
        groups.setdefault(seller_key(r.cart), {})[r.cart.uid] = r.cart
    fees = {k: shipping_fee(list(v.values())) for k, v in groups.items()}

    # 배송비를 낼 예산: 판매자 상품 금액이 가장 큰 예산
    order = {src: i for i, src in enumerate(sources(results))}
    share: dict[str, dict[str, int]] = {}
    for r in bought:
        d = share.setdefault(seller_key(r.cart), {})
        d[r.excel.source] = d.get(r.excel.source, 0) + amounts[id(r)]
    owner = {k: min(d, key=lambda src: (-d[src], order[src])) for k, d in share.items()}
    last_row = {seller_key(r.cart): id(r) for r in bought if r.excel.source == owner[seller_key(r.cart)]}

    for r in results:
        if source is not None and r.excel.source != source:
            continue
        if not is_bought(r):
            s.excluded.append(r)
            continue
        e, c = r.excel, r.cart
        amount = amounts[id(r)]
        qty = _qty_for(r, uid_count[c.uid] > 1)
        notes = []
        if qty != e.qty:
            notes.append(f"수량 {e.qty}→{qty}")
        if amount != e.amount:
            notes.append(f"금액 {e.amount:,}→{amount:,}")
        spec, qty2, price, why = whole_price(e.spec, qty, amount)
        if why:
            notes.append(why)
        s.lines.append(Line(e.name, spec, qty2, e.unit_name, price, amount, e.purpose,
                            "item", e.row, " · ".join(notes), excel_amount=e.amount, source=e.source))
        s.goods += amount
        k = seller_key(c)
        if last_row[k] == id(r) and fees[k]:
            items = groups[k].values()
            sub = sum(x.total for x in items)
            fo = max(x.free_over for x in items)
            why = f"{c.seller} 묶음 {sub:,}원" + (f" < 무료 기준 {fo:,}원" if fo else "")
            if len(share[k]) > 1:
                why += f" · 여러 예산 합산 묶음(이 예산 {share[k][e.source]:,}원으로 가장 큼)"
            s.lines.append(Line("배송비", c.seller, 1, "건", fees[k], fees[k], e.purpose, "ship", 0, why, source=e.source))
            s.ship += fees[k]
    return s
