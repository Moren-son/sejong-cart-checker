"""품명 비교 정확도 측정 (모델 없이, 1초)

    python tools/eval_names.py

tests/name_pairs.py 의 같은 물건(POS) 30쌍 / 다른 물건(NEG) 30쌍으로
  · 1등 정답률: 엑셀 품명마다 장바구니(모든 상품 60개) 중 점수 1등이 정답인가
  · 후보 인정: POS 점수가 NAME_MIN 이상(=찾음) / NEG 점수가 NAME_MIN 이상(=엉뚱한 후보)
  · 확신: NEG 점수가 NAME_SURE 이상(=금액이 달라도 초록이 될 위험)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.matcher import NAME_MIN, NAME_SURE, name_score
from tests.name_pairs import NEG, POS


def main():
    cart = list(dict.fromkeys([b for _, b in POS] + [b for _, b in NEG]))
    top1 = [(a, b, max(cart, key=lambda c: name_score(a, c))) for a, b in POS]
    hit = sum(g == b for _, b, g in top1)
    pos_ok = [(a, b) for a, b in POS if name_score(a, b) >= NAME_MIN]
    neg_c = [(a, b) for a, b in NEG if name_score(a, b) >= NAME_MIN]
    neg_s = [(a, b) for a, b in NEG if name_score(a, b) >= NAME_SURE]
    print(f"1등 정답률      {hit}/{len(POS)}")
    print(f"같은 물건 찾음  {len(pos_ok)}/{len(POS)}  (점수 {NAME_MIN} 이상)")
    print(f"다른 물건 후보  {len(neg_c)}/{len(NEG)}  (낮을수록 좋음)")
    print(f"다른 물건 확신  {len(neg_s)}/{len(NEG)}  (0이어야 함)")
    for a, b, g in top1:
        if g != b:
            print(f"  ✗ {a} → {g}  (정답 {b}: {name_score(a, b):.2f} / 1등 {name_score(a, g):.2f})")
    for a, b in neg_c:
        print(f"  ! {a} ↔ {b}  {name_score(a, b):.2f}")
    return hit, len(pos_ok), len(neg_c), len(neg_s)


if __name__ == "__main__":
    main()
