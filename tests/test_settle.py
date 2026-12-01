"""settle 단위 검사: 수량 반영 · 배송비 무료 기준 · 합산 배분 · 구매 제외"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from core.models import CartItem, ExcelRow
from core.matcher import match
from core.settle import settle

C = lambda uid, name, qty, total, fee=0, free=0, g="A", ok=True: CartItem(uid, g, name, "", qty, total, total, fee, free, ok, "", False, g)
E = lambda row, name, qty, amount, spec="": ExcelRow(row, name, spec, qty, "개", amount // qty, amount)

cart = [C("1", "연필 세트", 3, 9000, 3000, 50000, "A"),      # 수량 다름(엑셀 2) → 3으로 반영
        C("2", "지우개 묶음", 1, 2000, 3000, 50000, "A"),    # 같은 판매자 → 배송비 한 번
        C("3", "공책 대형", 10, 60000, 3000, 50000, "B"),    # 무료 기준 넘음 → 배송비 0
        C("4", "가위 안전", 2, 4000, 2500, 0, "C"),          # 조건 없는 배송비
        C("5", "풀 단종", 1, 1000, 0, 0, "D", ok=False)]     # 구매 불가
rows = [E(2, "연필 세트", 2, 6000), E(3, "지우개 묶음", 1, 2000), E(4, "공책 대형", 4, 24000), E(5, "공책 대형", 6, 36000),
        E(6, "가위 안전", 2, 4000), E(7, "풀 단종", 1, 1000), E(8, "배송비", 1, 3000), E(9, "없는 물건", 1, 500)]
res = match(rows, cart)
for r in res:
    print(r.excel.row, r.status, r.cart.name if r.cart else "-", r.buy)
s = settle(res)
for ln in s.lines:
    print(f"  {ln.kind:<4} {ln.name:<8} {ln.spec:<4} {ln.qty:>3} {ln.price:>7,} {ln.amount:>7,} {ln.note}")
print("goods", s.goods, "ship", s.ship, "pay", s.pay, "excel", s.excel_total, "diff", s.diff)
L = {(l.name, l.excel_row): l for l in s.lines}
assert L[("연필 세트", 2)].qty == 3 and L[("연필 세트", 2)].amount == 9000 and L[("연필 세트", 2)].price == 3000
assert L[("공책 대형", 4)].amount + L[("공책 대형", 5)].amount == 60000 and L[("공책 대형", 4)].qty == 4
ships = [l for l in s.lines if l.kind == "ship"]
assert [(l.spec, l.amount) for l in ships] == [("A", 3000), ("C", 2500)], ships
assert s.goods == 9000 + 2000 + 60000 + 4000 and s.ship == 5500 and s.pay == 80500
assert {r.excel.row for r in s.excluded} == {7, 8, 9}
assert sum(l.amount for l in s.lines) == s.pay
print("settle OK")

# ── 예산 여러 개: 같은 판매자가 두 예산에 걸칠 때 배송비는 한 번, 금액 큰 예산에
import dataclasses
cart2 = [C("a", "색연필 24색", 1, 20000, 3000, 50000, "S"), C("b", "스케치북 대형", 1, 15000, 3000, 50000, "S"),
         C("c", "물감 세트", 1, 8000, 2500, 0, "T")]
ra = [dataclasses.replace(x, source="A.xls") for x in [E(2, "색연필 24색", 1, 20000)]]
rb = [dataclasses.replace(x, source="B.xls") for x in [E(2, "스케치북 대형", 1, 15000), E(3, "물감 세트", 1, 8000)]]
res2 = match(ra + rb, cart2)
tot, a, b = settle(res2), settle(res2, source="A.xls"), settle(res2, source="B.xls")
print("multi:", tot.pay, a.pay, b.pay, [(l.spec, l.amount, l.note) for l in a.lines + b.lines if l.kind == "ship"])
assert tot.ship == 3000 + 2500 and a.pay + b.pay == tot.pay
assert [l.spec for l in a.lines if l.kind == "ship"] == ["S"]      # S 판매자: A 20,000 > B 15,000 → A
assert [l.spec for l in b.lines if l.kind == "ship"] == ["T"]
# 합쳐서 무료 기준을 넘으면 배송비 없음
cart3 = [dataclasses.replace(c, free_over=30000) if c.group == "S" else c for c in cart2]
assert settle(match(ra + rb, cart3)).ship == 2500
print("multi settle OK")

# ── 원 단위 단가: 1,097원 × 50개 = 54,850원 → 규격 '50개', 수량 1, 단가 54,850
from core.settle import whole_price
assert whole_price("", 50, 54850) == ("50개", 1, 54850, "단가 1,097원(원 단위) → 50개 묶어 수량 1")
assert whole_price("M6", 50, 54850)[:3] == ("M6 x 50개", 1, 54850)
assert whole_price("", 4, 19200)[:3] == ("", 4, 4800)          # 4,800원 → 그대로
assert whole_price("", 3, 10000)[:3] == ("3개", 1, 10000)       # 3,333.3원 → 묶음
cart4 = [C("v", "변기커버 볼트 세트", 50, 54850, 0, 0, "V")]
s4 = settle(match([E(2, "변기커버 볼트", 50, 54850)], cart4))
l = s4.lines[0]
print("bolt:", l.spec, l.qty, l.price, l.amount, l.note)
assert (l.spec, l.qty, l.price, l.amount) == ("50개", 1, 54850, 54850)

# ── 품의 초과: 품목이 비싸지고 배송비가 생김
cart5 = [C("p", "A4 복사용지 박스", 1, 27000, 3000, 50000, "P")]
s5 = settle(match([E(2, "A4 복사용지 박스", 1, 25000)], cart5))
print("over:", s5.over, s5.over_reasons())
assert s5.over == 5000 and len(s5.over_reasons()) == 2
assert settle(match([E(2, "A4 복사용지 박스", 1, 31000)], cart5)).over == 0
print("won/over OK")
