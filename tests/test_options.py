"""엑셀 한 줄 ↔ 장바구니 같은 상품의 옵션 여러 줄 (2026-12 실제 사례: 트와인끈 6개 = 색상 옵션 6줄)
  ① 엑셀 '최대색상보유 트와인끈 6개 9,240원' → 옵션 6줄(각 1,540원)을 모두 묶어 일치, 6줄 모두 체크
  ② 결과 엑셀 1번 시트: 수량 6, 단가 1,540, 금액 9,240 (한 줄)
  ③ 체크 후 다시 읽은 값으로 묶음 금액 갱신, 금액 확인(verify)에서 차이 없음
  ④ 엑셀 수량이 옵션 일부만큼이면 금액이 가장 가까운 조합만 묶음
  ⑤ 엑셀 수량 1개 줄은 묶지 않음 / 다른 엑셀 줄이 쓰는 옵션은 가져오지 않음
"""
import os, sys, tempfile
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from core.models import CartItem, ExcelRow
from core.matcher import match, unmatched_cart
from core.settle import settle, is_bought
from core.verify import verify
from core.gmarket import refresh_cart_info

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

def C(uid, seller, name, opt, qty, total, ship=0, free=0, lst=None):
    return CartItem(uid, seller, name, opt, qty, lst or total, total, ship, free, True, "", False, seller)
E = lambda row, name, qty, price, amount, spec="": ExcelRow(row, name, spec, qty, "개", price, amount)

TWINE = "최대색상보유 트와인끈 선물포장끈 크리스마스 구디백 베이킹 답례품포장 모음전"
OPTS = ["2 컬러 조합 + 100 + 25YG_핑크+블루 2mm 1롤 100m (+500원)", "단색 + 100 + 25W3_핑크 2mm 1롤 100m (+500원)",
        "단색 + 100 + 25X9_라이트퍼플+화이트 2mm 1롤 100m (+500원)", "단색 + 100 + 25ZW_라임+화이트 2mm 1롤 100m (+500원)",
        "단색 + 100 + 25X1_라이트그린+화이트 2mm 1롤 100m (+500원)", "단색 + 100 + 25XF_그레이+화이트 2mm 1롤 100m (+500원)"]

def cart():
    out = [C(str(100 + k), "와니유니", TWINE, o, 1, 1540, 3000, 0, 1650) for k, o in enumerate(OPTS)]
    out += [C("201", "파이퍼맥스", "파이퍼맥스 크라프트 무인쇄 종이컵 6.5온스", "", 1, 13020, 3000, 30000),
            C("301", "판다50", "아트페이퍼 양면 무지 종이 카드", "", 8, 65840)]
    return out

rows = [E(5, "아트페이퍼 양면 무지 종이 카드", 8, 8230, 65840), E(9, "최대색상보유 트와인끈", 6, 1540, 9240),
        E(10, "파이퍼맥스 크라프트 무인쇄 종이컵", 1, 13020, 13020), E(12, "배송비", 2, 3000, 6000)]

# ① 옵션 6줄 묶음
items = cart()
res = {r.excel.row: r for r in match(rows, items)}
tw = res[9]
check(tw.status == "일치", f"트와인끈 일치 ({tw.status}, {tw.note})")
check(tw.cart and len(tw.cart.parts) == 6 and tw.cart.qty == 6 and tw.cart.total == 9240, "옵션 6줄 묶음 · 수량 6 · 9,240원")
check("옵션 6줄" in tw.note, "설명에 '옵션 6줄'")
uids = sorted({u for r in res.values() if is_bought(r) for u in r.cart.uids})
check(set(f"{100 + k}" for k in range(6)) <= set(uids) and len(uids) == 8, f"장바구니 체크할 줄 8개(트와인끈 6 + 2) ({len(uids)})")
check(not any(c.name == TWINE for c in unmatched_cart(list(res.values()), items)), "남은 장바구니 상품에 트와인끈 없음")

# ② 결과 줄
s = settle(list(res.values()))
ln = next(l for l in s.lines if l.name == "최대색상보유 트와인끈")
check((ln.qty, ln.price, ln.amount) == (6, 1540, 9240), f"결과 줄 6개 × 1,540 = 9,240 ({ln.qty}, {ln.price}, {ln.amount})")
ships = [l for l in s.lines if l.kind == "ship"]
check(sorted(l.spec for l in ships) == ["와니유니", "파이퍼맥스"] and s.ship == 6000, f"배송비 와니유니·파이퍼맥스 각 3,000 ({[(l.spec, l.amount) for l in ships]})")
check(s.pay == s.excel_total == 94100, f"최종 결제 = 엑셀 합계 94,100 ({s.pay:,} / {s.excel_total:,})")

# ③ 체크 후 다시 읽기 → 갱신·금액 확인
fresh = cart()
for c in fresh:
    c.checked = c.uid in uids
n = refresh_cart_info(list(res.values()), fresh)
check(n == 3 and tw.cart.checked and tw.cart.total == 9240, f"다시 읽은 값 반영(묶음 포함 {n}건)")
mm = verify(list(res.values()), s, s.pay, groups={}, fresh=fresh, missing=[])
check(mm == [], f"최종 금액 확인 차이 없음 ({[m.text() for m in mm]})")
fresh[2].checked = False
mm = verify(list(res.values()), s, s.pay - 1540, groups={}, fresh=fresh, missing=["102"])
check(any(m.kind == "체크" and m.what == "최대색상보유 트와인끈" for m in mm), "옵션 한 줄이 체크 안 되면 트와인끈 이름으로 알려 줌")

# ④ 일부만: 엑셀 3개 4,620원 → 옵션 3줄
res2 = {r.excel.row: r for r in match([E(9, "최대색상보유 트와인끈", 3, 1540, 4620)], cart())}
check(res2[9].status == "일치" and len(res2[9].cart.parts) == 3, f"3개 → 옵션 3줄 ({res2[9].status}, {len(res2[9].cart.parts)})")

# ⑤ 1개 줄은 묶지 않음 / 다른 줄이 쓰는 옵션 제외
res3 = {r.excel.row: r for r in match([E(9, "최대색상보유 트와인끈", 1, 3000, 3000)], cart())}
check(not res3[9].cart.parts, f"엑셀 1개 → 묶지 않음 ({res3[9].status})")
rows4 = [E(2, "트와인끈 그레이+화이트", 1, 1540, 1540), E(9, "최대색상보유 트와인끈", 5, 1540, 7700)]
res4 = {r.excel.row: r for r in match(rows4, cart())}
check(res4[2].cart and res4[2].cart.uid == "105", f"그레이 옵션은 2행이 씀 ({res4[2].cart and res4[2].cart.option})")
check(res4[9].status == "일치" and len(res4[9].cart.parts) == 5 and "105" not in res4[9].cart.uids,
      f"나머지 5줄만 묶음 ({res4[9].status}, {res4[9].cart.uids if res4[9].cart else None})")

print("\n" + ("모두 통과" if not fails else f"실패 {len(fails)}개"))
sys.exit(1 if fails else 0)
