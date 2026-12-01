"""
synonyms.py
같은 물건을 부르는 다른 이름(동의어) 사전 — AI 모델 없이, 용량 0, 즉시

  · 엑셀 품명에 사전 낱말이 있으면 같은 묶음의 다른 낱말로 바꾼 이름도 함께 비교 (점수 × SYN_WEIGHT)
      예) '두루마리 휴지' → '롤화장지', '화장지' … 로도 비교 → '깨끗한나라 3겹 롤화장지'를 찾음
  · '~'로 시작하는 낱말은 '알아보기만' 함(다른 이름으로 바꿔 넣지는 않음)
      예) '~휴지': 엑셀의 '휴지'는 알아보지만, 다른 품명을 '휴지'로 바꾸지 않음 → '물휴지'에 잘못 붙지 않게
  · 직접 추가: %LOCALAPPDATA%\\CartChecker\\동의어.txt  — 한 줄에 한 묶음, 쉼표로 구분
      예)  칠판지우개, 보드지우개
    (프로그램을 다시 켜면 반영. 파일이 없거나 깨져도 기본 사전으로 동작)

정확도 측정: python tools/eval_names.py   (tests/name_pairs.py 같은 물건 30쌍 / 다른 물건 30쌍)
"""
from __future__ import annotations

import re

SYN_WEIGHT = 0.95

# 한 줄 = 같은 물건. 학교·사무 물품 위주. 너무 넓은 낱말(예: '전지' = 건전지/큰 종이)은 넣지 않음
GROUPS: list[tuple[str, ...]] = [
    ("물티슈", "웨트티슈", "물휴지"),
    ("화이트보드마커", "보드마커", "보드마카", "화이트보드마카"),
    ("청소포", "더스터", "정전기청소포"),
    ("딱풀", "고체풀", "풀스틱"),
    ("손소독제", "손세정제", "새니타이저", "손소독젤", "핸드새니타이저"),
    ("종이컵", "일회용컵", "자판기컵"),
    ("쓰레기봉투", "비닐봉투", "분리수거봉투", "재활용봉투", "쓰레기봉지"),
    ("두루마리휴지", "롤화장지", "화장지", "두루마리", "~휴지"),
    ("핸드타월", "핸드타올", "페이퍼타올", "페이퍼타월", "종이타월"),
    ("키친타월", "키친타올", "주방타월"),
    ("각티슈", "미용티슈", "갑티슈"),
    ("코팅지", "라미네이팅필름", "코팅필름", "라미네이팅지"),
    ("박스테이프", "포장테이프", "opp테이프", "택배테이프"),
    ("스카치테이프", "매직테이프", "셀로판테이프", "투명테이프"),
    ("마스킹테이프", "종이테이프"),
    ("크레파스", "오일파스텔"),
    ("사인펜", "싸인펜"),
    ("유성매직", "유성펜", "네임펜"),
    ("형광펜", "하이라이터"),
    ("클리어파일", "클리어화일"),
    ("포스트잇", "점착메모지", "점착식메모지"),
    ("접이식의자", "폴딩의자", "폴딩스툴", "접이식스툴"),
    ("멀티탭", "멀티콘센트", "전원탭"),
    ("복사지", "복사용지"),
    ("나무젓가락", "일회용젓가락"),
    ("스테이플러", "호치키스", "호치케스", "스테플러"),
    ("스테이플러심", "호치키스심", "스테플러심"),
    ("칠판지우개", "보드지우개"),
    ("위생장갑", "비닐장갑", "일회용비닐장갑"),
    ("알루미늄호일", "쿠킹호일"),
    ("커피믹스", "믹스커피"),
    ("식탁보", "테이블보", "식탁비닐"),
    ("우드락", "폼보드"),
    ("usb메모리", "usb드라이브", "유에스비메모리"),
    ("수납함", "정리함", "수납박스", "정리박스"),
    ("라벨지", "라벨스티커"),
    ("칭찬스티커", "보상스티커"),
    ("공책", "노트"),
    ("연필깎이", "연필깍이"),
    ("훌라후프", "훌라우프"),
    ("글루건심", "핫멜트스틱"),
    ("자석", "마그넷"),
]


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z가-힣~]", "", (s or "").lower())


def _load_user() -> list[tuple[str, ...]]:
    try:
        from .secure_browser.paths import APP_DIR
        text = (APP_DIR / "동의어.txt").read_text(encoding="utf-8-sig")
    except Exception:
        return []
    out = []
    for line in text.splitlines():
        line = line.split("#", 1)[0]
        words = tuple(w for w in (_norm(x) for x in line.split(",")) if len(w.lstrip("~")) >= 2)
        if len(words) >= 2:
            out.append(words)
    return out


class Synonyms:
    def __init__(self, groups: list[tuple[str, ...]]):
        # 알아볼 낱말(긴 것부터) → (낱말, 바꿔 넣을 다른 이름들)
        self.terms: list[tuple[str, list[str]]] = []
        self.group: dict[str, int] = {}                 # 낱말 → 묶음 번호
        for gi, g in enumerate(groups):
            words = [_norm(w) for w in g]
            plain = [w for w in words if not w.startswith("~")]
            for w in words:
                key = w.lstrip("~")
                self.group.setdefault(key, gi)
                self.terms.append((key, [p for p in plain if p != key]))
        self.terms.sort(key=lambda t: -len(t[0]))

    def variants(self, norm_name: str) -> list[tuple[str, str]]:
        """정리된 품명 → [(바꾼 이름, '원래낱말=바꾼낱말')]. 가장 긴 사전 낱말 하나만 바꿈"""
        for key, others in self.terms:
            if key and key in norm_name:
                return [(norm_name.replace(key, o, 1), f"{key}={o}") for o in others]
        return []


    def conflict(self, a: str, b: str) -> bool:
        """엑셀 낱말이 장바구니에서는 '다른 물건의 더 긴 이름' 속에만 있음
        예) 엑셀 '휴지' ↔ 장바구니 '물휴지'(물티슈 묶음) → True"""
        for key, _ in self.terms:
            if key and key in a:
                g = self.group[key]
                return any(len(t) > len(key) and key in t and t in b and t not in a and self.group[t] != g
                           for t in self.group)
        return False


_inst: Synonyms | None = None


def get() -> Synonyms:
    global _inst
    if _inst is None:
        _inst = Synonyms(GROUPS + _load_user())
    return _inst
