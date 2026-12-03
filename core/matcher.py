"""
matcher.py
엑셀 품목 ↔ 장바구니 상품 대조

1) 품명 정리: 괄호 속 배송 메모, 'N개/N개입' 같은 수량 표기, 특수문자 제거
2) 유사도: 글자 2개 묶음(bigram) 기준
      0.7 × (엑셀 품명이 장바구니 이름에 얼마나 들어있나) + 0.3 × (반대 방향)
   + 금액 일치 보너스 0.08, 수량 일치 보너스 0.05
3) 전체 후보 쌍을 점수순으로 정렬해 1:1 배정(앞 품목이 좋은 후보를 먼저 가져가는 문제 방지)
4) 남은 엑셀 행은 '같은 상품을 여러 줄로 나눠 적은 경우'인지 확인 → 합계가 맞으면 합산 일치
5) 판정: 금액 = 줄 합계, 또는 줄 합계 + 판매자 배송비 → 일치 / 배송비 포함 일치

보강
  · 동의어 사전(synonyms.py): '휴지'↔'롤화장지'처럼 이름이 다른 같은 물건 (AI 모델 없이, 용량 0)
  · 규격 검사: 엑셀 숫자(8면체·A4·100L)가 장바구니에 없거나, AA↔AAA처럼 규격 글자가 다르거나,
    장바구니에만 '리필잉크·교체용' 같은 부속품 낱말이 있으면 감점
  · 매칭 기억(memory.py): 예전에 직접 고른 상품은 0.98, 아니라고 한 상품은 후보에서 제외
  정확도 측정: python tools/eval_names.py
"""

from __future__ import annotations

import re

from . import synonyms
from .models import CartItem, ExcelRow, RowResult, OK_STATUSES, make_bundle

NAME_MIN = 0.45      # 이 아래는 후보로 보지 않음
NAME_SURE = 0.70     # 이 아래면 금액이 맞지 않을 때 '확인 필요'
MEMORY_OK = 0.98     # 직접 고른 적 있는 상품
SUGGEST_MIN = 0.15   # 못 찾은 줄에 '가장 비슷한 상품'을 제안하는 최소 점수(너무 엉뚱한 건 제안 안 함)

_MEMO = re.compile(r"[(\[（【]([^)\]）】]*(배송|무료|별도|포함|삭제|합배송|택배)[^)\]）】]*)[)\]）】]?")
_QTY = re.compile(r"\d+\s*(개입|개|ea|EA|매입|세트|팩|입)(?![가-힣])")


def normalize(s: str) -> str:
    s = _MEMO.sub(" ", s or "")
    s = re.sub(r"^\(.*?\)", " ", s)            # '(예스24배송)' 같은 머리 괄호
    s = _QTY.sub(" ", s)
    s = s.lower()
    return re.sub(r"[^0-9a-z가-힣]", "", s)


def _bigrams(s: str) -> set[str]:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    ga, gb = _bigrams(a), _bigrams(b)
    fwd = 1.0 if a in b else (len(ga & gb) / len(ga) if ga else 0.0)
    rev = len(ga & gb) / len(gb) if gb else 0.0
    s = 0.7 * fwd + 0.3 * rev
    # 숫자(8면체, GAN356, 2판 …)가 장바구니 이름에 없으면 감점
    nums = re.findall(r"\d+", a)
    if nums and not all(n in b for n in nums):
        s *= 0.8
    return s


_ACCESSORY = ("리필잉크", "잉크리필", "교체용", "호환용", "리필심", "전용케이스", "부품")


def _spec_factor(a: str, b: str) -> float:
    """규격이 다르면 감점: a = 엑셀(정리된 이름), b = 장바구니(정리된 이름)"""
    f = 1.0
    bd = set(re.findall(r"\d+", b))
    if any(n not in bd for n in re.findall(r"\d+", a)):            # 숫자는 통째로 같아야(8 ≠ 18)
        f *= 0.85
    bl = set(re.findall(r"[a-z]+", b))
    for t in set(re.findall(r"[a-z]+", a)):                         # AA ↔ AAA 처럼 같은 글자로 된 다른 규격
        if t not in bl and any(set(c) == set(t) for c in bl):
            f *= 0.5
            break
    if any(w in b and w not in a for w in _ACCESSORY):               # 장바구니에만 '리필잉크' 같은 부속품 낱말
        f *= 0.6
    if synonyms.get().conflict(a, b):                                # '휴지' ↔ '물휴지' 처럼 다른 물건 이름 속 글자
        f *= 0.4
    return f


def name_match(excel_name: str, cart_name: str) -> tuple[float, str]:
    """(점수, 동의어 근거) — 근거는 동의어 덕분에 찾았을 때만 '휴지=롤화장지'"""
    b = normalize(cart_name)
    a = normalize(excel_name)
    main = re.sub(r"[(\[（【].*?([)\]）】]|$)", " ", excel_name or "")   # 괄호 내용 전부 제거한 핵심 품명
    am = normalize(main)
    plain = max(_score(a, b), 0.95 * _score(am, b), _word_score(main, b))
    syn, why = 0.0, ""
    syns = synonyms.get()
    for src, w in ((a, 1.0), (am, 0.95)):
        for v, label in syns.variants(src):
            if label.split("=", 1)[1] not in b:      # 장바구니 이름에 그 다른 이름이 실제로 있어야 함
                continue
            s = w * synonyms.SYN_WEIGHT * _score(v, b)
            if s > syn:
                syn, why = s, label
    f = _spec_factor(am or a, b)
    if syn > plain:
        return syn * f, why
    return plain * f, ""


def name_score(excel_name: str, cart_name: str) -> float:
    return name_match(excel_name, cart_name)[0]


def _word_score(main: str, cart_norm: str) -> float:
    """낱말 순서가 달라도: 엑셀 품명 낱말(2글자 이상)이 모두 장바구니 이름에 있으면 0.85 (예: '식탁 비닐')"""
    words = [w for w in (normalize(x) for x in re.split(r"[\s/·,:]+", main or "")) if len(w) >= 2]
    if len(words) < 2:
        return 0.0
    hit = sum(w in cart_norm for w in words)
    return 0.85 * hit / len(words) if hit == len(words) else 0.0


def price_close(e: ExcelRow, c: CartItem, ratio: float = 0.10) -> bool:
    """엑셀 금액이 장바구니 금액(배송비 포함/제외)과 ±10% 안"""
    if not e.amount:
        return False
    return any(abs(v - e.amount) <= e.amount * ratio for v in (c.total, c.total + c.ship_fee))


def _amount_kind(e: ExcelRow, c: CartItem) -> tuple[str, int]:
    if e.amount == c.total:
        return "exact", c.total
    if c.ship_fee and e.amount == c.total + c.ship_fee:
        return "ship", c.total + c.ship_fee
    return "", c.total


def _qty_ok(e: ExcelRow, c: CartItem) -> bool:
    return c.qty in (e.qty, e.qty * e.spec_count)


def _judge(r: RowResult):
    e, c = r.excel, r.cart
    kind, amt = _amount_kind(e, c)
    r.cart_amount = amt
    notes = {"memory": ["이전에 직접 고른 상품"]}.get(r.via, [])
    if r.via == "syn" and r.syn:
        notes.append(f"같은 뜻 낱말로 찾음({r.syn.replace('=', '→')})")
    if not c.available:
        r.status, r.buy = "구매 불가", False
        r.note = " · ".join([*notes, c.status or "주문할 수 없는 상품"])
        return
    if kind == "exact":
        r.status = "일치"
    elif kind == "ship":
        r.status = "배송비 포함 일치"
        notes.append(f"엑셀 금액에 배송비 {c.ship_fee:,}원 포함")
    elif not _qty_ok(e, c):
        r.status = "수량 다름"
        notes.append(f"엑셀 {e.qty * e.spec_count}개 / 장바구니 {c.qty}개")
    else:
        r.status = "금액 다름"
        d = c.total - e.amount
        if c.ship_fee and abs(c.total + c.ship_fee - e.amount) < abs(d):
            r.cart_amount = c.total + c.ship_fee
            d = r.cart_amount - e.amount
            notes.append(f"배송비 {c.ship_fee:,}원 포함 기준")
        notes.append(f"장바구니가 {abs(d):,}원 {'저렴' if d < 0 else '비쌈'}")
    if kind and not _qty_ok(e, c):
        notes.append(f"수량 표기 다름(엑셀 {e.qty}{'×' + str(e.spec_count) if e.spec_count > 1 else ''} / 장바구니 {c.qty})")
    if r.score < NAME_SURE and not kind and not r.manual:
        r.status = "확인 필요"
        notes.insert(0, "품명이 비슷하지 않음")
    r.buy = r.status != "확인 필요"
    if not r.buy and price_close(e, c):
        # 품명은 애매하지만 금액이 품의와 비슷 → 노란색(확인 필요)으로 두되 장바구니 체크는 함
        r.buy = True
        notes.append("금액이 비슷해 체크함")
    r.note = " · ".join(notes)


def match(excel_rows: list[ExcelRow], cart: list[CartItem], memory=None) -> list[RowResult]:
    """memory: MatchMemory(직접 고친 매칭) — 없어도 됨"""
    results = [RowResult(excel=e) for e in excel_rows]
    cart_norm = [normalize(c.name) for c in cart]

    def rare_bonus(ename: str, j: int) -> float:
        """엑셀 품명의 단어가 장바구니 전체에서 이 상품에만 있으면 가산 (예: '페르마')"""
        main = re.sub(r"[(\[（【].*?([)\]）】]|$)", " ", ename)
        for w in re.split(r"[\s/·,:]+", main):
            w = normalize(w)
            if len(w) >= 3 and w in cart_norm[j] and sum(w in cn for cn in cart_norm) == 1:
                return 0.2
        return 0.0

    pairs = []
    for i, r in enumerate(results):
        e = r.excel
        if e.is_shipping:
            r.status, r.note = "배송비", "판매자 배송비 줄(대조 제외)"
            continue
        for j, c in enumerate(cart):
            ns, syn = max(name_match(e.name, c.name + " " + c.option), name_match(e.name, c.name))
            ns = min(1.0, ns + rare_bonus(e.name, j)) if ns >= 0.3 else ns
            via = "syn" if syn else ""
            mem = memory.lookup(e.name, c) if memory is not None else None
            if mem == "no":
                continue
            if mem == "ok":
                ns, via = max(ns, MEMORY_OK), "memory"
            if ns < NAME_MIN:
                continue
            kind, _ = _amount_kind(e, c)
            bonus = (0.08 if kind else 0) + (0.05 if _qty_ok(e, c) else 0) + (0.02 if c.available else 0)
            pairs.append((ns + bonus, ns, i, j, via, syn))
    pairs.sort(key=lambda x: -x[0])

    used_r, used_c = set(), set()
    for total, ns, i, j, via, syn in pairs:
        if i in used_r or j in used_c:
            continue
        used_r.add(i); used_c.add(j)
        results[i].cart, results[i].score, results[i].via, results[i].syn = cart[j], ns, via, syn
        _judge(results[i])

    # 엑셀 한 줄이 장바구니의 '같은 상품 옵션 여러 줄'을 합친 것 (예: 트와인끈 6개 = 색상 옵션 6줄)
    in_bundle = _bundle_options(results, cart, used_c)

    # 같은 상품을 엑셀에서 여러 줄로 나눈 경우 (예: 1개 + 5개 → 장바구니 6개 한 줄)
    for i, r in enumerate(results):
        if i in used_r or r.excel.is_shipping:
            continue
        best = None
        for total, ns, ii, j, _via, _syn in pairs:
            if ii == i and j in used_c and j not in in_bundle and ns >= NAME_SURE:
                best = (ns, j)
                break
        if not best:
            continue
        ns, j = best
        c = cart[j]
        group = [x for x in results if x.cart is c] + [r]
        s = sum(x.excel.amount for x in group)
        q = sum(x.excel.qty * x.excel.spec_count for x in group)
        if s in (c.total, c.total + c.ship_fee) or q == c.qty:
            r.cart, r.score = c, ns
            used_r.add(i)
            ok = s in (c.total, c.total + c.ship_fee)
            base = c.total + (c.ship_fee if s == c.total + c.ship_fee else 0)
            acc = 0
            for k, x in enumerate(group):   # 장바구니 금액을 수량 비율로 나눠 각 행에 배분
                share = base - acc if k == len(group) - 1 else round(base * x.excel.qty * x.excel.spec_count / (q or 1))
                acc += share
                x.cart_amount = share
                x.status = "합산 일치" if ok else "금액 다름"
                x.note = f"엑셀 {len(group)}줄 합계 {s:,}원 = 장바구니 한 줄 {c.qty}개" if ok else \
                    f"엑셀 {len(group)}줄 합계 {s:,}원 / 장바구니 {x.cart_amount:,}원"
                x.buy = True

    # 못 찾은 줄: 남은 장바구니 상품 중 가장 비슷한 것을 '확인 필요'로 제안(자동 체크 안 함)
    #   → 사용자가 [이 상품이 맞아요]를 누르면 직접 지정한 매칭으로 바뀜(매칭 기억에도 남음)
    taken = {id(x) for r in results if r.cart is not None for x in (r.cart, *r.cart.parts)}
    sugg = []
    for i, r in enumerate(results):
        if r.cart is not None or r.excel.is_shipping:
            continue
        for j, c in enumerate(cart):
            if id(c) in taken or not c.available:
                continue
            if memory is not None and memory.lookup(r.excel.name, c) == "no":
                continue
            ns = max(name_score(r.excel.name, c.name + " " + c.option), name_score(r.excel.name, c.name))
            if ns >= SUGGEST_MIN:
                kind, _ = _amount_kind(r.excel, c)
                sugg.append((ns + (0.1 if kind else 0) + (0.05 if price_close(r.excel, c) else 0), ns, i, j))
    sugg.sort(key=lambda x: -x[0])
    used_c = set()
    for _total, ns, i, j in sugg:
        r = results[i]
        if r.cart is not None or j in used_c:
            continue
        used_c.add(j)
        c = cart[j]
        r.cart, r.score, r.via = c, ns, "suggest"
        _, r.cart_amount = _amount_kind(r.excel, c)
        r.status, r.buy = "확인 필요", False
        r.note = "가장 비슷한 상품(확인 안 됨) · 맞으면 [이 상품이 맞아요]"
    for r in results:
        if r.cart is None and not r.excel.is_shipping:
            r.status, r.note, r.buy = "장바구니에 없음", "비슷한 상품을 찾지 못함", False
    return results


def rematch(r: RowResult, cart_item: CartItem | None):
    """사용자가 표에서 직접 상품을 바꿀 때"""
    r.cart, r.manual, r.via = cart_item, True, ""
    if cart_item is None:
        r.status, r.note, r.buy, r.cart_amount = "장바구니에 없음", "직접 매칭 해제", False, 0
        return
    r.score = name_score(r.excel.name, cart_item.name)
    _judge(r)
    r.note = ("직접 지정 · " + r.note).strip(" ·")


def unmatched_cart(results: list[RowResult], cart: list[CartItem]) -> list[CartItem]:
    used = {id(x) for r in results if r.cart for x in (r.cart, *r.cart.parts)}
    return [c for c in cart if id(c) not in used]


BUNDLE_MAX = 14      # 옵션 줄 조합을 모두 따져 보는 최대 줄 수(넘으면 앞쪽 줄까지만)


def _bundle_options(results: list[RowResult], cart: list[CartItem], used_c: set[int]) -> set[int]:
    """엑셀 한 줄 ↔ 장바구니 같은 상품의 옵션 여러 줄.
    엑셀 수량이 연결된 장바구니 줄보다 많고 금액이 맞지 않을 때, 같은 판매자·같은 상품명의 남은 옵션 줄 중
    금액 합계가 엑셀 금액에 가장 가까운 조합을 골라 묶는다(±10% 안이거나 수량이 맞을 때만).
    반환: 묶음에 들어간 장바구니 줄 번호"""
    index = {id(c): j for j, c in enumerate(cart)}
    in_bundle: set[int] = set()
    for r in results:
        c, e = r.cart, r.excel
        if c is None or c.parts or r.manual or r.via == "memory" or r.status in OK_STATUSES or not c.available:
            continue
        want_qty = e.qty * e.spec_count
        if want_qty <= c.qty or not e.amount:
            continue
        sibs = [x for j, x in enumerate(cart) if j not in used_c and x is not c and x.available
                and x.group == c.group and x.name == c.name][:BUNDLE_MAX]
        if not sibs:
            continue

        def gap(tot):
            return min(abs(tot - e.amount), abs(tot + c.ship_fee - e.amount) if c.ship_fee else abs(tot - e.amount))

        best = None
        for mask in range(1, 1 << len(sibs)):
            pick = [x for k, x in enumerate(sibs) if mask >> k & 1]
            tot = c.total + sum(x.total for x in pick)
            qty = c.qty + sum(x.qty for x in pick)
            key = (gap(tot), qty not in (e.qty, want_qty), -len(pick))
            if best is None or key < best[0]:
                best = (key, pick)
        (d, qty_off, _), pick = best
        if d >= gap(c.total) or (d > e.amount * 0.10 and qty_off):
            continue
        parts = sorted([c, *pick], key=lambda x: index[id(x)])        # 장바구니 순서대로
        for x in pick:
            used_c.add(index[id(x)])
        in_bundle.update(index[id(x)] for x in parts)
        r.cart = make_bundle(parts)
        _judge(r)
        r.note = (f"같은 상품 옵션 {len(parts)}줄을 묶어 연결 · " + r.note).strip(" ·")
    return in_bundle
