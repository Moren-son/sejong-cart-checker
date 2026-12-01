"""매칭 기억 · 동의어 사전 단위 검사 (브라우저 없이)
  ① 기억이 비어 있으면 기억 없이 한 결과와 같음
  ② 직접 고른 상품 → 다음 대조에서 바로 매칭(점수가 낮던 이름도)
  ③ 아니라고 한 상품 → 후보에서 빠짐
  ④ 저장·불러오기, 깨진 파일, 상품명이 조금 바뀌어도 기억 유지
  ⑤ 동의어: 물티슈→웨트티슈, 복사지→복사용지 / 규격 다름(AA↔AAA, 리필잉크)은 확신하지 않음
"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")   # 실제 로그인 프로필·기록을 건드리지 않음
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from pathlib import Path
from core.models import CartItem, ExcelRow
from core.matcher import match, NAME_SURE
from core.memory import MatchMemory

C = lambda uid, name, qty, total: CartItem(uid, "S", name, "", qty, total, total, 0, 0, True, "", False, "S")
E = lambda row, name, qty, amount: ExcelRow(row, name, "", qty, "개", amount // qty, amount)

cart = [C("1", "깨끗한나라 웨트티슈 캡형 100매", 2, 8000),
        C("2", "모나미 보드마카 12색 세트", 1, 15000),
        C("3", "스테들러 지우개 526", 3, 3000),
        C("4", "A4 복사용지 80g 2500매", 1, 25000)]
rows = [E(2, "물티슈", 2, 8000),             # 글자로는 못 찾음 → 동의어 사전으로
        E(3, "보드마카", 1, 15000),
        E(4, "지우개", 3, 3000),
        E(5, "복사지", 1, 24000)]            # 동의어로 찾지만 금액 다름

tmp = Path(tempfile.mkdtemp())
fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

def by_row(res):
    return {r.excel.row: r for r in res}

# ① 기본 동작 그대로
base = by_row(match(rows, cart))
same = by_row(match(rows, cart, memory=MatchMemory(tmp / "empty.json")))
check(all((base[k].cart and base[k].cart.uid) == (same[k].cart and same[k].cart.uid) and base[k].status == same[k].status for k in base),
      "빈 기억 = 기억 없이 한 결과")
check(base[2].cart and base[2].cart.uid == "1" and base[2].status == "일치" and base[2].via == "syn" and base[2].buy,
      f"물티슈 → 웨트티슈(동의어)로 찾고 금액 같음 → 일치 ({base[2].status}, {base[2].via})")
check("같은 뜻 낱말로 찾음(물티슈→웨트티슈)" in base[2].note, f"설명에 동의어 근거 ({base[2].note})")
check(base[5].cart and base[5].cart.uid == "4" and base[5].status == "금액 다름", f"복사지 → 복사용지, 금액 다름 ({base[5].status})")
check(base[3].cart and base[3].cart.uid == "2" and base[3].status == "일치", "보드마카는 글자 비교로 일치")

# ② 기억: 맞음
mem = MatchMemory(tmp / "m.json")
mem.remember("물티슈", cart[0])
mem.save()
r = by_row(match(rows, cart, memory=MatchMemory(tmp / "m.json")))
check(r[2].cart and r[2].cart.uid == "1" and r[2].status == "일치" and r[2].via == "memory",
      f"기억한 상품으로 매칭 ({r[2].status}, {r[2].note})")
check("이전에 직접 고른 상품" in r[2].note, "설명에 '이전에 직접 고른 상품'")

# ③ 기억: 아님
mem.reject("보드마카", cart[1]); mem.save()
r = by_row(match(rows, cart, memory=MatchMemory(tmp / "m.json")))
check(r[3].cart is None or r[3].cart.uid != "2", "아니라고 한 상품은 후보에서 빠짐")
mem.remember("보드마카", cart[1]); mem.save()
r = by_row(match(rows, cart, memory=MatchMemory(tmp / "m.json")))
check(r[3].cart and r[3].cart.uid == "2", "다시 맞다고 하면 '아님' 기억이 지워짐")

# ④ 저장·깨진 파일·이름 조금 바뀜
check(len(MatchMemory(tmp / "m.json")) == 2, f"저장 후 다시 읽기 ({len(MatchMemory(tmp / 'm.json'))}건)")
(tmp / "bad.json").write_text("{not json", encoding="utf-8")
check(len(MatchMemory(tmp / "bad.json")) == 0, "깨진 파일이어도 빈 기억으로 시작")
renamed = [C("1", "(무료배송) 깨끗한나라  웨트티슈/캡형 100매", 2, 8000)] + cart[1:]
r = by_row(match(rows, renamed, memory=MatchMemory(tmp / "m.json")))
check(r[2].cart and r[2].cart.uid == "1" and r[2].via == "memory", "배송 메모·띄어쓰기가 바뀌어도 기억 유지")
refill = [C("1", "모나미 보드마카 12색 세트 리필잉크", 1, 15000)]
check(MatchMemory(tmp / "m.json").lookup("보드마카", refill[0]) is None, "'리필'처럼 낱말이 붙은 다른 상품에는 기억을 쓰지 않음")
other = [C("9", "스카트 물걸레 청소포", 2, 8000)] + cart[1:]
check(MatchMemory(tmp / "m.json").lookup("물티슈", other[0]) is None, "전혀 다른 상품에는 기억을 쓰지 않음")
MatchMemory(tmp / "m.json").clear()
check(not (tmp / "m.json").exists(), "기억 지우기")


# ⑤ 동의어·규격
from core.matcher import name_score, NAME_MIN
check(name_score("두루마리 휴지", "깨끗한나라 3겹 롤화장지 30m 30롤") >= NAME_SURE, "두루마리 휴지 → 롤화장지")
check(name_score("휴지", "깨끗한나라 물휴지 100매") < NAME_MIN, "'휴지'를 '물휴지'에 붙이지 않음")
check(name_score("건전지 AA", "에너자이저 알카라인 건전지 AAA 24입") < NAME_MIN, "AA ↔ AAA 는 후보가 아님")
check(name_score("주사위 세트 8면체", "12면체 주사위 세트(10개입/보관케이스)") < NAME_MIN, "8면체 ↔ 12면체 는 후보가 아님")
check(name_score("보드마카", "모나미 보드마카 리필잉크 12색") < NAME_SURE, "리필잉크는 확신하지 않음")
check(name_score("종이컵", "일회용 접시 종이 원형 50매") < NAME_MIN, "종이컵 ↔ 종이 접시 아님")

print("FAILED" if fails else "ALL OK", len(fails))
sys.exit(1 if fails else 0)
