from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CartItem:
    uid: str                 # 장바구니 고유 ID(체크박스 id) — 같은 상품을 두 번 담아도 구분
    seller: str
    name: str
    option: str
    qty: int
    list_total: int          # 할인 전 줄 합계
    total: int               # 최종 줄 합계 (= 단가 × 수량, 화면에 보이는 금액)
    ship_fee: int = 0        # 판매자 묶음 배송비(조건부 무료 전 기준)
    free_over: int = 0       # N원 이상 무료배송 조건 (0 = 없음)
    available: bool = True
    status: str = ""         # 판매 종료 등
    checked: bool = False
    group: str = ""          # 판매자 묶음 id(같은 판매자 배송비 계산용)

    @property
    def unit(self) -> int:
        return self.total // self.qty if self.qty else self.total

    @property
    def label(self) -> str:
        return f"{self.name} [{self.option}]" if self.option else self.name


@dataclass
class ExcelRow:
    row: int                 # 엑셀 행 번호(1부터)
    name: str
    spec: str
    qty: int
    unit_name: str
    price: int               # 단가
    amount: int              # 금액
    purpose: str = ""
    source: str = ""         # 이 행이 나온 엑셀 파일 경로(예산 하나 = 파일 하나)
    edited: bool = False     # 대조 화면에서 품명·금액을 직접 고침
    orig_name: str = ""      # 고치기 전 값(설명에 표시)
    orig_amount: int = 0

    @property
    def is_shipping(self) -> bool:
        n = self.name.replace(" ", "")
        return n.startswith("배송비") and len(n) <= 6

    @property
    def spec_count(self) -> int:
        """규격의 'N개' → N (없으면 1)"""
        import re
        m = re.search(r"(\d+)\s*개", self.spec or "")
        return int(m.group(1)) if m else 1


@dataclass
class RowResult:
    excel: ExcelRow
    cart: CartItem | None = None
    status: str = ""         # 일치 / 배송비 포함 일치 / 합산 일치 / 금액 다름 / 수량 다름 / 확인 필요 / 장바구니에 없음 / 구매 불가 / 배송비
    note: str = ""
    score: float = 0.0
    cart_amount: int = 0     # 비교에 쓴 장바구니 금액(배송비 포함 시 포함)
    buy: bool = False        # 장바구니에서 체크할지
    manual: bool = False     # 사용자가 직접 지정
    syn: str = ""            # 동의어로 찾았을 때 근거(예: "휴지=롤화장지")
    via: str = ""            # 자동 매칭 근거: "" 글자 비교 / "syn" 동의어 / "memory" 매칭 기억 / "suggest" 못 찾아서 가장 비슷한 상품을 제안(확인 전)

    @property
    def diff(self) -> int:
        if self.cart is None:
            return 0
        return self.cart_amount - self.excel.amount


OK_STATUSES = {"일치", "배송비 포함 일치", "합산 일치"}
