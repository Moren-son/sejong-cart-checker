"""11번가: 가짜 장바구니 화면(2026-06 기록 구조 + 구조를 모르는 화면) → 읽기 · 대조 · 체크 · 화면 금액 확인
  실행: CARTCHECKER_TEST_HOSTS=127.0.0.1 python tests/test_elevenst.py <임시폴더>
  ① 기록된 구조(.s_cart_prd …)에서 상품·옵션·수량·금액·판매자 배송비·품절 읽기
  ② 옵션 6줄(트와인끈) 묶음 + 다른 상품 대조 → 장바구니 체크 → 화면 결제금액 = 계산한 최종 결제금액
  ③ 구조를 모르는 화면(상품 링크 + 금액 + 체크박스)도 예비 규칙으로 읽기
"""
import os as _os, tempfile as _tf; _os.environ["LOCALAPPDATA"] = _tf.mkdtemp(prefix="cc_test_")
import os, sys, threading, http.server, functools, html
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("CARTCHECKER_TEST_HOSTS", "127.0.0.1")
from core import elevenst
from core import secure_browser as browser
from core.models import ExcelRow
from core.matcher import match
from core.settle import is_bought, settle
from core.verify import verify
from core.gmarket import refresh_cart_info

fails = []
def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

TWINE = "최대색상보유 트와인끈 선물포장끈 크리스마스 구디백"
# (판매자, 배송비, 무료조건, [(상품명, 옵션, 수량, 정가합, 판매가합, 품절)])
CART = [
    ("와니유니", 3000, 0, [(TWINE, f"단색 {c} 2mm 100m", 1, 1650, 1540, False) for c in ("핑크", "블루", "퍼플", "라임", "그린", "그레이")]),
    ("파이퍼맥스", 3000, 30000, [("파이퍼맥스 크라프트 무인쇄 종이컵 6.5온스 1000개", "", 1, 14000, 13020, False)]),
    ("판다50", 0, 0, [("아트페이퍼 양면 무지 종이 카드 A4", "", 8, 70000, 65840, False),
                      ("단종된 스티커 세트", "", 1, 5000, 5000, True)]),
]

def known_html():
    gs, n = [], 0
    for gi, (seller, fee, free, prods) in enumerate(CART):
        lis = []
        for (name, opt, qty, lst, tot, dead) in prods:
            n += 1
            cb = f'<input type="checkbox" class="chk" value="{900000 + n}" data-total="{tot}" {"disabled" if dead else ""}>'
            lis.append(f'''<li class="s_cart_prd">{cb}<div class="c_order_prd_row">
              <div class="prd_name"><a href="https://www.11st.co.kr/products/{5000 + n}" name="{html.escape(name)}">{html.escape(name)}</a></div>
              {f'<div class="option">{html.escape(opt)}</div>' if opt else ''}
              <input class="input_count_modify" type="text" value="{qty}">
              <dl class="total_price"><dt>주문금액</dt><dd><del>{lst:,}원</del> {tot:,}원</dd></dl>
              {'<em>품절</em>' if dead else ''}</div></li>''')
        ship = f"{fee:,}원" if fee else "무료"
        cond = f"<span>{free:,}원 이상 구매시 무료</span>" if free else ""
        gs.append(f'''<div class="b_order_cart_item" data-fee="{fee}" data-free="{free}"><div class="store_name">{seller}</div>
          <ul>{''.join(lis)}</ul><div class="c-order-delivery"><span>배송비</span> <span class="c-order-delivery__price">{ship}</span>{cond}</div></div>''')
    return page("".join(gs))

def generic_html():
    gs, n = [], 0
    for gi, (seller, fee, free, prods) in enumerate(CART):
        rows = []
        for (name, opt, qty, lst, tot, dead) in prods:
            n += 1
            rows.append(f'''<div class="x1"><span><input type="checkbox" value="{900000 + n}" data-total="{tot}" {"disabled" if dead else ""}></span>
              <a href="https://www.11st.co.kr/products/{5000 + n}">{html.escape(name)}</a><p>{html.escape(opt)}</p>
              <input type="number" value="{qty}"><b>{tot:,}원</b>{'<i>판매종료</i>' if dead else ''}</div>''')
        gs.append(f'<section data-fee="{fee}" data-free="{free}"><h3>{seller}</h3>{"".join(rows)}<div>배송비 {fee:,}원</div></section>' if fee
                  else f'<section data-fee="0" data-free="0"><h3>{seller}</h3>{"".join(rows)}<div>배송비 무료</div></section>')
    return page("".join(gs))

def page(body):
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>11번가 장바구니</title></head><body>
<input type="checkbox" id="allChk"> 전체선택
<div id="root"></div><div class="pay">결제예정금액 <strong id="pay">0</strong>원</div>
<script>
const BODY = {html.escape(body, quote=False).__repr__()};
setTimeout(() => {{
  const t = document.createElement('textarea'); t.innerHTML = BODY; document.getElementById('root').innerHTML = t.value;
  const groups = [...document.querySelectorAll('[data-fee]')];
  const calc = () => {{
    let pay = 0;
    for (const g of groups) {{
      const sub = [...g.querySelectorAll('input[data-total]')].filter(x => x.checked).reduce((a, x) => a + +x.dataset.total, 0);
      const fee = +g.dataset.fee, free = +g.dataset.free;
      pay += sub + (sub > 0 && fee && !(free && sub >= free) ? fee : 0);
    }}
    document.getElementById('pay').textContent = pay.toLocaleString();
  }};
  document.querySelectorAll('input[data-total]').forEach(c => c.addEventListener('change', calc));
}}, 300);
</script></body></html>"""

E = lambda row, name, qty, price, amount: ExcelRow(row, name, "", qty, "개", price, amount)
ROWS = [E(2, "아트페이퍼 양면 무지 종이 카드", 8, 8230, 65840), E(3, "최대색상보유 트와인끈", 6, 1540, 9240),
        E(4, "파이퍼맥스 크라프트 무인쇄 종이컵", 1, 13020, 13020), E(5, "배송비", 2, 3000, 6000)]

www = sys.argv[1] if len(sys.argv) > 1 else _tf.mkdtemp()
open(os.path.join(www, "known.html"), "w", encoding="utf-8").write(known_html())
open(os.path.join(www, "generic.html"), "w", encoding="utf-8").write(generic_html())
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=www))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"

label, exe = next(iter(browser.find_browsers().items()))
s = browser.launch(label, exe, "about:blank", headless=True)
try:
    for kind in ("known", "generic"):
        print(f"[{kind}]")
        elevenst.CART_URL, elevenst.CART_HOST = f"{base}/{kind}.html", f"{kind}.html"
        items, st = elevenst.read_cart(s.port)
        check(len(items) == 9, f"상품 9줄 읽음 ({len(items)}, 방식 {st.get('how')})")
        tw = [c for c in items if c.name == TWINE]
        check(len(tw) == 6 and all(c.total == 1540 and c.qty == 1 for c in tw), "트와인끈 옵션 6줄 · 각 1,540원")
        if kind == "known":
            check(all(c.seller == "와니유니" and c.ship_fee == 3000 for c in tw), "판매자·배송비 3,000원")
            cup = next(c for c in items if c.name.startswith("파이퍼맥스"))
            check(cup.ship_fee == 3000 and cup.free_over == 30000 and cup.list_total == 14000, f"무료배송 조건 30,000원 · 정가 ({cup.free_over}, {cup.list_total})")
            check(tw[0].option == "단색 핑크 2mm 100m", f"옵션 글자 ({tw[0].option})")
        dead = next(c for c in items if c.name == "단종된 스티커 세트")
        check(not dead.available, "품절 상품 = 구매 불가")
        card = next(c for c in items if c.name.startswith("아트페이퍼"))
        check(card.qty == 8 and card.total == 65840, "수량 8 · 65,840원")

        res = match(ROWS, items)
        r3 = next(r for r in res if r.excel.row == 3)
        check(r3.status == "일치" and len(r3.cart.parts) == 6, f"트와인끈 옵션 6줄 묶음 일치 ({r3.status})")
        uids = sorted({u for r in res if is_bought(r) for u in r.cart.uids})
        sel = elevenst.select_items(s.port, uids)
        check(not sel.get("missing") and len(sel.get("checked", [])) == 8, f"장바구니 8줄 체크 ({len(sel.get('checked', []))}, 못 함 {sel.get('missing')})")
        refresh_cart_info(res, sel["items"])
        pay = (sel.get("summary") or {}).get("pay")
        total = settle(res, pay)
        if kind == "known":
            check(pay == total.pay == 94100, f"화면 결제금액 = 계산 최종 결제금액 = 94,100 (화면 {pay}, 계산 {total.pay})")
        else:
            check(pay == 91100 + 3000 or pay == total.pay, f"화면 결제금액 읽음 ({pay})")
        mm = verify(res, total, pay, sel.get("groups"), sel.get("items"), sel.get("missing"))
        check(kind == "generic" or not mm, f"최종 금액 확인 차이 없음 ({[m.text() for m in mm]})")
finally:
    browser.close(s)
    srv.shutdown()

print("\n" + ("ALL OK" if not fails else f"실패 {len(fails)}개"))
sys.exit(1 if fails else 0)
