"""못 찾은 줄 → 가장 비슷한 상품을 '확인 필요'로 제안
  ① 제안은 체크하지 않고(buy=False) 결제·엑셀 1번 시트에서 빠짐
  ② 이미 다른 줄이 쓰는 상품, 구매 불가 상품, '아님' 기억 상품은 제안 안 함
  ③ 전혀 비슷하지 않으면 '장바구니에 없음'
  ④ 사용자가 확정(set_match)하면 일반 매칭으로 판정 + 기억, 같은 상품을 제안받던 다른 줄은 제안 취소
  ⑤ 표는 한 목록: 없음 → 확인 → 일치 순
"""
import os, sys, tempfile
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from core.models import CartItem, ExcelRow
from core.matcher import match
from core.memory import MatchMemory
from core.settle import settle

C = lambda uid, name, qty, total, ok=True: CartItem(uid, "S", name, "", qty, total, total, 0, 0, ok, "", False, "S")
E = lambda row, name, qty, amount: ExcelRow(row, name, "", qty, "개", amount // qty, amount)
fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

cart = [C("1", "모나미 보드마카 12색 세트", 1, 15000),
        C("2", "깨끗한나라 웨트티슈 캡형 100매", 2, 8000),
        C("3", "스테들러 지우개 526", 3, 3000),
        C("4", "단종 축구 골대", 1, 20000, ok=False)]
rows = [E(2, "보드마카", 1, 15000),       # 일치
        E(3, "위생 티슈", 2, 8000),       # 글자로 확정 못 함 → 웨트티슈 제안
        E(4, "모나미 마카", 1, 9000),     # 비슷한 보드마카는 2행이 씀 → 그 상품은 제안 안 함
        E(5, "축구공 5호", 1, 20000)]     # 비슷한 것 없음
res = {r.excel.row: r for r in match(rows, cart)}
check(res[2].status == "일치", "보드마카 일치")
check(res[3].via == "suggest" and res[3].cart.uid == "2" and res[3].status == "확인 필요" and not res[3].buy,
      f"위생 티슈 → 웨트티슈 제안·체크 안 함 ({res[3].status}, {res[3].note})")
check("가장 비슷한 상품" in res[3].note, "설명에 '가장 비슷한 상품'")
check(res[3].cart_amount == 8000, "제안 상품 금액 표시")
check(res[4].cart is None or res[4].cart.uid not in ("1", "4"), f"다른 줄이 쓰는 상품·구매 불가 상품은 제안 안 함 ({res[4].cart and res[4].cart.name})")
check(res[5].status == "장바구니에 없음" and res[5].cart is None, f"구매 불가 상품만 비슷함 → 제안 안 함·장바구니에 없음 ({res[5].status})")
st = settle(list(res.values()))
check(all(ln.excel_row != 3 for ln in st.lines if ln.kind == "item"), "제안 줄은 결제·1번 시트에서 빠짐")

mem = MatchMemory(os.path.join(os.environ["LOCALAPPDATA"], "m.json"))
mem.reject("위생 티슈", cart[1])
res2 = {r.excel.row: r for r in match(rows, cart, memory=mem)}
check(res2[3].cart is None or res2[3].cart.uid != "2", "'아님' 기억한 상품은 제안 안 함")

# ④·⑤ 화면에서 확정
from PySide6.QtWidgets import QApplication
import app
qa = QApplication.instance() or QApplication([])
w = app.Main()
w.excel_rows, w.cart = rows, cart
w.results = match(rows, cart, memory=w.memory)
w.show_rows()
order = [w.results[w.tbl.item(k, 2).data(app.Qt.UserRole)].status for k in range(w.tbl.rowCount())]
tones = [app.tone_of(x) for x in order]
check(w.tbl.rowCount() == 4 and tones == sorted(tones, key=["bad", "warn", "ok"].index) and order[-1] == "일치", f"한 목록·없음→확인→일치 순 ({order})")
check("비슷한 상품 제안 1개" in w.list_note.text(), f"목록 위 안내 ({w.list_note.text()})")
k = next(k for k in range(w.tbl.rowCount()) if w.results[w.tbl.item(k, 2).data(app.Qt.UserRole)].excel.row == 3)
w.tbl.setCurrentCell(k, 2)
check(not w.b_confirm.isHidden(), "제안 줄을 고르면 [이 상품이 맞아요] 버튼")
w.confirm_suggestion()
r3 = next(r for r in w.results if r.excel.row == 3)
check(r3.status == "일치" and r3.buy and r3.manual and r3.via == "", f"확정 → 일치·체크 ({r3.status}, {r3.note})")
check(w.memory.lookup("위생 티슈", cart[1]) == "ok", "확정한 매칭은 기억")
w.tbl.setCurrentCell(0, 2)
check(w.b_confirm.isHidden() or w.selected().via == "suggest", "제안이 아닌 줄에서는 버튼 숨김")

# 다른 줄이 제안받던 상품을 직접 고르면 그 제안은 취소
w.results = match(rows, cart, memory=MatchMemory(os.path.join(os.environ["LOCALAPPDATA"], "m2.json")))
r3 = next(r for r in w.results if r.excel.row == 3); r5 = next(r for r in w.results if r.excel.row == 5)
w.set_match(r5, cart[1])
check(r3.cart is None and r3.status == "장바구니에 없음", "같은 상품을 다른 줄에서 고르면 제안 취소")

print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
