"""품명 비교 정확도 하한선 — 사전·규칙을 고치다 정확도가 떨어지면 실패 (python tests/test_names.py)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8")
from tools.eval_names import main

hit, found, neg_cand, neg_sure = main()
ok = hit >= 28 and found >= 29 and neg_cand <= 2 and neg_sure == 0
print("ALL OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
