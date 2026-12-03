"""
verify.py
체크한 뒤 '장바구니 최종 금액' ↔ '결과 엑셀(최종 파일)' 대조

최종가격으로만 사야 하므로 두 값이 같아야 한다. 다르면 어느 건이 다른지 보고한다.
  1) 품목: 장바구니 상품의 체크 후 금액 ↔ 엑셀 줄 금액
  2) 판매자 묶음: 지마켓 요약 상자(상품금액 − 할인금액 + 배송비 = 주문금액) ↔ 그 판매자 엑셀 줄 합계·배송비 줄
  3) 체크 상태: 엑셀에 없는 상품이 체크돼 있거나, 체크해야 할 상품이 안 됐는지
  4) 전체: 장바구니 화면 '총 결제금액' ↔ 엑셀 전체 합계(모든 예산)
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import CartItem, RowResult, make_bundle
from .settle import Settlement, is_bought, seller_key


@dataclass
class Mismatch:
    kind: str        # 품목 / 판매자 / 체크 / 전체
    what: str        # 품목명·판매자명
    excel: int | None
    cart: int | None
    detail: str = ""

    @property
    def diff(self) -> int:
        return (self.cart or 0) - (self.excel or 0)

    def text(self) -> str:
        nums = ""
        if self.excel is not None and self.cart is not None:
            nums = f"엑셀 {self.excel:,}원 / 장바구니 {self.cart:,}원 ({self.diff:+,}원)"
        return f"[{self.kind}] {self.what}: " + " · ".join(x for x in (nums, self.detail) if x)


def verify(results: list[RowResult], total: Settlement, screen_pay: int | None,
           groups: dict[str, dict] | None = None, fresh: list[CartItem] | None = None,
           missing: list[str] | None = None) -> list[Mismatch]:
    out: list[Mismatch] = []
    groups = groups or {}
    bought = [r for r in results if is_bought(r)]
    by_uid = {c.uid: c for c in (fresh or [])}
    want = {u for r in bought for u in r.cart.uids}
    part_name = {u: r.excel.name for r in bought for u in r.cart.uids}
    for r in bought:                    # 옵션 묶음: 다시 읽은 줄들을 묶어 엑셀 한 줄과 비교
        ps = r.cart.parts
        if ps and all(p.uid in by_uid for p in ps):
            by_uid[r.cart.uid] = make_bundle([by_uid[p.uid] for p in ps])

    # 1) 품목: 체크 후 다시 읽은 장바구니 금액과 엑셀 줄 금액 (한 상품을 여러 줄이 나눠 쓰면 합으로)
    lines_by_uid: dict[str, int] = {}
    name_by_uid: dict[str, str] = {}
    rows = {(r.excel.source, r.excel.row): r for r in bought}
    for ln in total.lines:
        if ln.kind != "item":
            continue
        r = rows.get((ln.source, ln.excel_row))
        if r is None:
            continue
        lines_by_uid[r.cart.uid] = lines_by_uid.get(r.cart.uid, 0) + ln.amount
        name_by_uid.setdefault(r.cart.uid, ln.name)
    for uid, amt in lines_by_uid.items():
        c = by_uid.get(uid)
        if c is not None and c.total != amt:
            out.append(Mismatch("품목", name_by_uid[uid], amt, c.total, f"장바구니 상품: {c.label[:40]}"))

    # 2) 판매자 묶음: 지마켓이 계산한 주문금액(할인·배송비 포함)
    ship_lines = {ln.spec: ln.amount for ln in total.lines if ln.kind == "ship"}
    seen = set()
    covered: set[str] = set()     # 요약 상자로 확인한 판매자 묶음(그 안의 차이는 판매자 항목에 이미 들어 있음)
    for r in bought:
        k = seller_key(r.cart)
        if k in seen:
            continue
        seen.add(k)
        g = groups.get(r.cart.group) or {}
        if "order" not in g:
            continue                       # 요약 상자를 못 읽은 화면 → 전체 금액으로만 확인
        covered.add(r.cart.group)
        uids = {x.cart.uid for x in bought if seller_key(x.cart) == k}
        goods = sum(lines_by_uid.get(u, 0) for u in uids)
        ship = ship_lines.get(r.cart.seller, 0)
        if goods + ship != g["order"]:
            why = []
            if g.get("discount"):
                why.append(f"지마켓 할인 {g['discount']:,}원(엑셀에 반영 안 됨)")
            if g.get("ship", 0) != ship:
                why.append(f"배송비 엑셀 {ship:,}원 / 장바구니 {g['ship']:,}원")
            if g.get("goods") is not None and g["goods"] != goods:
                why.append(f"상품금액 엑셀 {goods:,}원 / 장바구니 {g['goods']:,}원")
            out.append(Mismatch("판매자", r.cart.seller or k, goods + ship, g["order"], " · ".join(why)))

    # 3) 체크 상태
    for u in missing or []:
        if u in name_by_uid or u in want:
            nm = name_by_uid.get(u) or part_name.get(u, u)
            out.append(Mismatch("체크", nm, None, None, "장바구니에서 체크되지 않음 → 결제금액에서 빠짐"))
    for c in fresh or []:
        if c.checked and c.uid not in want:
            out.append(Mismatch("체크", c.label[:40], None, c.total,
                                f"엑셀에 없는 상품이 체크돼 있음 ({c.total:,}원이 결제금액에 더해짐)"))

    # 4) 전체
    if screen_pay is not None and screen_pay != total.pay:
        # 판매자 차이 + (요약 상자로 확인 못 한 묶음의) 품목 차이와 엑셀에 없는 체크 상품 — 두 번 세지 않기
        explained = sum(m.diff for m in out if m.kind == "판매자")
        explained += sum(c.total - lines_by_uid[u] for u, c in by_uid.items()
                         if u in lines_by_uid and c.group not in covered)
        explained += sum(c.total for c in fresh or [] if c.checked and c.uid not in want and c.group not in covered)
        rest = screen_pay - total.pay - explained
        detail = "" if not rest else f"위 항목으로 설명되지 않는 {rest:+,}원(장바구니 전체 할인·쿠폰 등)"
        out.append(Mismatch("전체", "총 결제금액", total.pay, screen_pay, detail))
    return out
