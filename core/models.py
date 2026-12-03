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
    parts: list = field(default_factory=list)   # 옵션 묶음일 때 실제 장바구니 줄들(엑셀 한 줄 = 같은 상품 옵션 여러 줄)

    @property
    def uids(self) -> list[str]:
        """장바구니에서 체크할 실제 줄 id — 옵션 묶음이면 묶인 줄 전부"""
        return [p.uid for p in self.parts] if self.parts else [self.uid]

    @property
    def unit(self) -> int:
        return self.total // self.qty if self.qty else self.total

    @property
    def label(self) -> str:
        return f"{self.name} [{self.option}]" if self.option else self.name


def make_bundle(items: list[CartItem]) -> CartItem:
    """같은 상품의 옵션 여러 줄 → 엑셀 한 줄에 연결할 묶음(수량·금액은 합계, 체크는 줄마다)"""
    b = CartItem(uid="+".join(x.uid for x in items), seller=items[0].seller, name=items[0].name, option="",
                 qty=0, list_total=0, total=0, ship_fee=items[0].ship_fee, free_over=items[0].free_over,
                 group=items[0].group, parts=list(items))
    sync_bundle(b)
    return b


def sync_bundle(b: CartItem):
    """묶인 줄의 값(체크 후 다시 읽은 금액·배송비 등)으로 묶음 합계를 다시 계산"""
    ps = b.parts
    b.qty = sum(p.qty for p in ps)
    b.total = sum(p.total for p in ps)
    b.list_total = sum(p.list_total for p in ps)
    b.ship_fee = max(p.ship_fee for p in ps)
    b.free_over = max(p.free_over for p in ps)
    b.available = all(p.available for p in ps)
    b.status = next((p.status for p in ps if p.status), "")
    b.checked = all(p.checked for p in ps)
    opts = [p.option for p in ps if p.option]
    b.option = f"옵션 {len(ps)}줄" + (": " + " / ".join(opts) if opts else "")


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
