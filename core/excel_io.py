"""
excel_io.py
엑셀(.xls/.xlsx) 읽기 — 헤더 이름으로 열을 자동 인식
결과 저장 — 1시트: 물품내역 서식(구매 줄·장바구니 수량·금액·판매자 배송비, 합계 줄 없음, 수량·단위 필수)
            2시트: 대조결과(색상 표시)
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from .models import ExcelRow, RowResult, OK_STATUSES
from .settle import Settlement, is_bought, settle

DEFAULT_UNIT = "개"   # 단위(필수*)가 비어 있을 때

HEADER_KEYS = {
    "name":    ["품명"],
    "spec":    ["규격"],
    "qty":     ["수량"],
    "unit":    ["단위"],
    "price":   ["단가"],
    "amount":  ["금액"],
    "purpose": ["용도"],
}


def resource_path(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def _to_int(v, default=0) -> int:
    if v is None or v == "":
        return default
    try:
        return int(round(float(str(v).replace(",", "").replace("원", "").strip())))
    except (TypeError, ValueError):
        return default


def _to_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _load_rows(path: Path) -> list[list]:
    if path.suffix.lower() == ".xls":
        import xlrd
        sh = xlrd.open_workbook(str(path)).sheet_by_index(0)
        return [sh.row_values(r) for r in range(sh.nrows)]
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    wb.close()
    return rows


def _detect_header(rows: list[list]) -> tuple[int, dict[str, int]]:
    for ri, row in enumerate(rows[:20]):
        cells = [re.sub(r"\(B\)|[\s*()（）]", "", _to_str(c)) for c in row]
        if not any(c == "품명" or c.endswith("품명") for c in cells):
            continue
        cols: dict[str, int] = {}
        for ci, c in enumerate(cells):
            for key, words in HEADER_KEYS.items():
                if key in cols:
                    continue
                if key == "amount" and "단가" in c:
                    continue
                if key == "name" and c != "품명" and not c.endswith("품명"):
                    continue
                if any(w in c for w in words):
                    cols[key] = ci
        if "name" in cols:
            return ri, cols
    raise ValueError("엑셀에서 '품명' 머리글을 찾지 못했어요. 첫 시트에 품명/수량/단가/금액 열이 있는지 확인해 주세요.")


def read_excel(path: str | Path) -> list[ExcelRow]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"파일이 없어요: {path}")
    rows = _load_rows(path)
    hr, cols = _detect_header(rows)

    def get(row, key):
        i = cols.get(key)
        return row[i] if i is not None and i < len(row) else None

    out: list[ExcelRow] = []
    for ri in range(hr + 1, len(rows)):
        row = rows[ri]
        name = _to_str(get(row, "name"))
        if not name or name.replace(" ", "") in ("합계", "계", "총계", "소계"):
            continue
        qty = _to_int(get(row, "qty"), 1) or 1
        price = _to_int(get(row, "price"))
        amount = _to_int(get(row, "amount"))
        if amount == 0 and price:
            amount = price * qty
        if price == 0 and amount:
            price = amount // qty
        out.append(ExcelRow(
            row=ri + 1, name=name, spec=_to_str(get(row, "spec")), qty=qty,
            unit_name=_to_str(get(row, "unit")), price=price, amount=amount,
            purpose=_to_str(get(row, "purpose")), source=str(path),
        ))
    if not out:
        raise ValueError("엑셀에 읽을 품목이 없어요.")
    return out


# ──────────────────────────────────────────────
# 결과 저장
#   1시트: 물품내역 서식(assets/template.xls) — 구매하는 줄만, 장바구니 수량·금액, 판매자 배송비 줄 (합계 줄 없음)
#   2시트: 대조결과 — 엑셀 모든 줄의 판정·차이(색상)와 결제 요약
# ──────────────────────────────────────────────
def write_result(excel_path: str | Path, results: list[RowResult], settlement: Settlement | None = None,
                 out_path: str | Path | None = None, overall: Settlement | None = None,
                 mismatches: list[str] | None = None) -> Path:
    """예산 하나(엑셀 파일 하나)의 결과 파일.
    results 에 여러 예산이 섞여 있으면 excel_path 에서 나온 행만 쓴다.
    overall: 여러 예산을 한 번에 결제할 때 전체 합계(2시트 요약에 함께 표시)"""
    src = str(Path(excel_path))
    if any(r.excel.source for r in results):
        mine = [r for r in results if r.excel.source == src]
        if not mine:
            raise ValueError(f"이 파일에서 읽은 품목이 없어요: {excel_path}")
        settlement = settlement or settle(results, source=src)
        results = mine
    import xlrd
    import xlwt
    from xlutils.copy import copy as xls_copy

    excel_path = Path(excel_path)
    s = settlement or settle(results)
    out = Path(out_path) if out_path else excel_path.parent / f"물품내역_결제_{datetime.now():%Y%m%d_%H%M%S}.xls"

    tpl = resource_path("assets/template.xls")
    rb = xlrd.open_workbook(str(tpl), formatting_info=True)
    wb = xls_copy(rb)
    ws = wb.get_sheet(0)

    def style(fmt=None, color=None, bold=False, align=None):
        st = xlwt.XFStyle()
        f = xlwt.Font(); f.name = "맑은 고딕"; f.height = 200; f.bold = bold
        st.font = f
        b = xlwt.Borders(); b.left = b.right = b.top = b.bottom = xlwt.Borders.THIN
        st.borders = b
        if fmt:
            st.num_format_str = fmt
        if color is not None:
            p = xlwt.Pattern(); p.pattern = xlwt.Pattern.SOLID_PATTERN; p.pattern_fore_colour = color
            st.pattern = p
        if align:
            a = xlwt.Alignment(); a.horz = align; st.alignment = a
        return st

    # ── 1시트: 물품내역 서식 (합계 줄 없음 — 업로드 서식 그대로)
    #    필수(*) 열: 수량·단위 → 비어 있으면 수량 1, 단위 '개'(배송비 '건')
    st_txt, st_num = style(), style("#,##0")
    r_i = 1
    for ln in s.lines:
        qty = ln.qty if ln.qty and ln.qty > 0 else 1
        unit = (ln.unit_name or "").strip() or ("건" if ln.kind == "ship" else DEFAULT_UNIT)
        for c, v, st in [(0, ln.name, st_txt), (1, ln.spec, st_txt), (2, qty, st_num), (3, unit, st_txt),
                         (4, ln.price, st_num), (5, ln.amount, st_num), (6, ln.purpose, st_txt)]:
            ws.write(r_i, c, v, st)
        r_i += 1

    # ── 2시트: 대조결과
    COLOR = {"ok": 0x2A, "warn": 0x2B, "bad": 0x2D, "gray": 0x16}  # light green / light yellow / rose / grey
    rs = wb.add_sheet("대조결과")
    heads = ["엑셀행", "엑셀 품명", "규격", "엑셀 수량", "엑셀 금액", "장바구니 상품", "옵션", "판매자",
             "장바구니 수량", "장바구니 금액", "차이", "판정", "구매", "비고"]
    widths = [6, 30, 10, 8, 12, 45, 25, 16, 10, 12, 10, 14, 6, 40]
    h = style(color=0x16, bold=True, align=xlwt.Alignment.HORZ_CENTER)
    for c, (t, w) in enumerate(zip(heads, widths)):
        rs.write(0, c, t, h)
        rs.col(c).width = 256 * w
    bought = {id(r) for r in results if is_bought(r)}
    for i, r in enumerate(results, start=1):
        tone = ("ok" if r.status in OK_STATUSES else "gray" if r.status == "배송비"
                else "bad" if r.status in ("장바구니에 없음", "구매 불가") else "warn")
        t, n = style(color=COLOR[tone]), style("#,##0", color=COLOR[tone])
        c = r.cart
        note = r.note
        if r.excel.is_shipping:
            note = "장바구니 판매자 배송비로 대체"
        elif id(r) not in bought:
            note = ("구매 제외 · " + note).strip(" ·")
        vals = [(r.excel.row, n), (r.excel.name, t), (r.excel.spec, t), (r.excel.qty, n), (r.excel.amount, n),
                (c.name if c else "", t), (c.option if c else "", t), (c.seller if c else "", t),
                (c.qty if c else "", n), (r.cart_amount if c else "", n), (r.diff if c else "", n),
                (r.status, t), ("○" if id(r) in bought else "", t), (note, t)]
        for col, (v, st) in enumerate(vals):
            rs.write(i, col, v, st)

    # 결제 요약
    i = len(results) + 2
    lab, num = style(bold=True, color=0x16), style("#,##0", bold=True)
    summary = [
        ("엑셀 합계(원래)", s.excel_total),
        ("상품 합계(장바구니)", s.goods),
        ("배송비 합계", s.ship),
        ("최종 결제금액", s.pay),
        ("차이(최종 - 엑셀)", s.diff),
    ]
    if overall is not None:
        summary += [("전체 예산 최종 결제금액", overall.pay), ("전체 예산 엑셀 합계", overall.excel_total)]
    if s.screen_pay is not None:
        summary += [("장바구니 화면 총 결제금액", s.screen_pay), ("화면과 차이", s.screen_diff)]
    for k, (name, v) in enumerate(summary):
        rs.write(i + k, 1, name, lab)
        rs.write(i + k, 4, v, num)
    k = i + len(summary)
    if s.screen_diff:
        rs.write(k, 1, "※ 장바구니 화면 금액과 다릅니다(쿠폰·배송비 조건 등). 결제 전 화면을 확인하세요.",
                 style(color=COLOR["warn"]))
        k += 1
    if s.over:
        rs.write(k, 1, f"※ 품의금액 {s.over:,}원 초과", style(color=COLOR["bad"], bold=True))
        for j, why in enumerate(s.over_reasons(), start=1):
            rs.write(k + j, 1, why, style(color=COLOR["bad"]))
        k += len(s.over_reasons()) + 1
    # 장바구니 최종 금액(체크 후) ↔ 이 결과 엑셀
    if mismatches is None:
        rs.write(k, 1, "※ 장바구니 최종 금액과 맞춰 보기 전 값입니다(체크 후 다시 저장 권장)", style(color=COLOR["warn"]))
        k += 1
    elif not mismatches:
        rs.write(k, 1, "✓ 장바구니 최종 금액(체크 후)과 일치", style(color=COLOR["ok"], bold=True))
        k += 1
    else:
        rs.write(k, 1, f"※ 장바구니 최종 금액과 다른 건 {len(mismatches)}개", style(color=COLOR["bad"], bold=True))
        for j, t in enumerate(mismatches, start=1):
            rs.write(k + j, 1, t, style(color=COLOR["bad"]))
        k += len(mismatches) + 1
    for ln in s.won_digit_lines():
        rs.write(k, 1, f"※ 금액에 원 단위가 있음: {ln.name} {ln.amount:,}원 — 확인 필요", style(color=COLOR["warn"]))
        k += 1

    wb.save(str(out))
    return out
