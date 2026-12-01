"""대조 화면에서 품명·엑셀 금액 직접 고치기
  ① 못 찾은 줄의 품명을 고치면 그 줄만 다시 찾음(다른 줄 매칭은 그대로)
  ② 엑셀 금액을 고치면 금액 판정이 바뀜(금액 다름 → 일치), 단가도 같이 바뀜
  ③ 설명에 원래 값이 남고, 결과 엑셀에 고친 값이 들어감
  ④ 이미 다른 줄이 쓰는 상품은 가져가지 않음 / 배송비 줄은 고칠 수 없음
"""
import os, sys, tempfile
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="cc_test_")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from core.models import CartItem, ExcelRow
from core.matcher import match

C = lambda uid, name, qty, total: CartItem(uid, "S", name, "", qty, total, total, 0, 0, True, "", False, "S")
E = lambda row, name, qty, amount: ExcelRow(row, name, "", qty, "개", amount // qty, amount)
fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

import app
qa = QApplication.instance() or QApplication([])
w = app.Main()
cart = [C("1", "모나미 보드마카 12색 세트", 1, 15000), C("2", "바람개비 만들기 DIY 30개", 1, 9000),
        C("3", "A4 복사용지 80g 2500매", 1, 25000)]
w.cart = cart
w.excel_rows = [E(2, "보드마카", 1, 15000), E(3, "바람주입핀", 1, 9000), E(4, "복사지", 1, 24000), E(5, "배송비", 1, 3000)]
w.results = match(w.excel_rows, cart)
w.show_rows()
R = {r.excel.row: r for r in w.results}
check(R[3].cart is None or R[3].via == "suggest", f"처음엔 '바람주입핀'을 확정하지 못함 ({R[3].status})")
check(R[4].status == "금액 다름", f"복사지 금액 다름 ({R[4].status})")

def cell(row_no, col):
    for i in range(w.tbl.rowCount()):
        it = w.tbl.item(i, col)
        if w.results[it.data(Qt.UserRole)].excel.row == row_no:
            return it

check(bool(cell(3, 2).flags() & Qt.ItemIsEditable) and bool(cell(3, 3).flags() & Qt.ItemIsEditable), "품명·금액 칸은 고칠 수 있음")
check(not (cell(5, 2).flags() & Qt.ItemIsEditable) and not (cell(2, 1).flags() & Qt.ItemIsEditable) and not (cell(2, 4).flags() & Qt.ItemIsEditable), "배송비 줄·판정·장바구니 칸은 고칠 수 없음")

# ① 품명 고치기 (표에 입력한 것처럼)
cell(3, 2).setText("바람개비 만들기"); qa.processEvents()
R = {r.excel.row: r for r in w.results}
check(R[3].cart and R[3].cart.uid == "2" and R[3].status == "일치", f"품명을 고치면 다시 찾아 일치 ({R[3].status}, {R[3].note})")
check("원래 품명 '바람주입핀'" in R[3].note, f"설명에 원래 품명 ({R[3].note})")
check(R[2].cart.uid == "1" and R[2].status == "일치", "다른 줄 매칭은 그대로")

# ② 금액 고치기
cell(4, 3).setText("25,000원"); qa.processEvents()
R = {r.excel.row: r for r in w.results}
check(R[4].excel.amount == 25000 and R[4].excel.price == 25000 and R[4].status == "일치",
      f"금액을 고치면 일치 ({R[4].status}, {R[4].excel.amount})")
check("원래 금액 24,000원" in R[4].note, f"설명에 원래 금액 ({R[4].note})")

# ④ 다른 줄이 쓰는 상품은 가져가지 않음
cell(4, 2).setText("모나미 보드마카"); qa.processEvents()
R = {r.excel.row: r for r in w.results}
check(R[4].cart is None or R[4].cart.uid != "1", "다른 줄이 쓰는 상품은 가져가지 않음")
check(R[2].cart.uid == "1", "원래 줄은 그대로")

# 같은 값이면 아무것도 안 바뀜
before = R[2].note
cell(2, 3).setText("15,000"); qa.processEvents()
check(not w.results[0].excel.edited and R[2].note == before, "같은 값이면 수정으로 보지 않음")

print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
