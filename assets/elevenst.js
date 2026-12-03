/*
 * elevenst.js — 11번가 장바구니 화면에서 상품을 읽고 체크하는 함수 (core/elevenst.py 가 전용 브라우저(CDP)에서 실행)
 *
 * 화면 구조(2026-06 기록, 실제 화면으로 다시 확인 필요):
 *   * 판매자 묶음 = .b_order_cart_item (판매자명 .store_name, 배송비 .c-order-delivery__price 등)
 *   * 상품 한 줄 = .s_cart_prd > .c_order_prd_row (이름 .prd_name a, 수량 .input_count_modify, 줄 합계 .total_price dd)
 *   * 체크박스 = 상품 줄 안의 input[type=checkbox]
 * 위 구조가 없으면 '상품 링크 하나 + 금액 + 체크박스'가 들어 있는 가장 작은 덩어리를 상품 줄로 본다(예비 규칙).
 * 이 파일에는 화면을 읽고 체크박스를 누르는 것 말고 다른 동작(결제·주소 읽기·서버 전송)을 넣지 말 것.
 */
globalThis.__cc11 = globalThis.__cc11 || (() => {
  const num = (t) => parseInt(String(t || '').replace(/[^0-9]/g, ''), 10) || 0;
  const txt = (el) => ((el && el.innerText) || '').trim();
  const PRD_LINK = 'a[href*="/products/"], a[href*="prdNo="], a[href*="ProductDetail"]';
  const DEAD = /품절|판매\s*종료|판매\s*중지|구매\s*불가|주문\s*불가|구매할 수 없/;

  // 상품 줄 목록: [{row, box, link, group}]
  function rows() {
    const known = [...document.querySelectorAll('.s_cart_prd')];
    if (known.length) {
      return known.map(el => ({ row: el, box: el.querySelector('input[type=checkbox]'),
        link: el.querySelector('.prd_name a') || el.querySelector(PRD_LINK), group: el.closest('.b_order_cart_item'), how: 'known' }));
    }
    const seen = new Set(), out = [];
    for (const c of document.querySelectorAll('input[type=checkbox]')) {
      let el = c;
      for (let i = 0; i < 8 && el; i++) {
        el = el.parentElement;
        if (!el) break;
        const links = new Set([...el.querySelectorAll(PRD_LINK)].map(a => a.getAttribute('href')));
        if (links.size > 1) break;
        if (links.size === 1 && /[\d,]+\s*원/.test(el.innerText)) {
          if (!seen.has(el)) { seen.add(el); out.push({ row: el, box: c, link: el.querySelector(PRD_LINK), group: null, how: 'generic' }); }
          break;
        }
      }
    }
    // 예비 규칙의 판매자 묶음: 상품 줄 여러 개를 품고 '배송비' 글자가 있는 가장 가까운 덩어리
    for (const r of out) {
      let g = r.row.parentElement;
      for (let i = 0; i < 6 && g; i++, g = g.parentElement) {
        if (/배송비/.test(g.innerText) && g !== document.body) { r.group = g; break; }
      }
    }
    return out;
  }

  const nameOf = (r) => {
    const a = r.link;
    return ((a && (a.getAttribute('name') || a.getAttribute('title') || a.innerText)) || '').replace(/\s+/g, ' ').trim();
  };
  const uidOf = (r, i) => (r.box && (r.box.value && /\d{4,}/.test(r.box.value) ? 'v' + r.box.value : r.box.id ? 'i' + r.box.id : '')) || 'n' + i;

  function state() {
    const t = document.body ? document.body.innerText : '';
    const rs = rows();
    return {
      url: location.href,
      header: null,
      rows: rs.length,
      how: rs.length ? rs[0].how : '',
      empty: /장바구니에 담긴 상품이 없|장바구니가 비어/.test(t),
      loading: !!document.querySelector('[class*="loading"]:not([style*="none"])'),
      loginLink: /login|signin/i.test(location.hostname + location.pathname),
    };
  }

  function groupInfo(g) {
    if (!g) return { seller: '', ship: '', freeOver: 0 };
    const s = g.querySelector('.store_name, [class*="store_name"], [class*="seller"]');
    const d = g.querySelector('.c-order-delivery__price, .delivery_price, .c-order-delivery__charge, [class*="delivery"] [class*="price"]');
    const t = g.innerText || '';
    const fm = t.match(/([\d,]+)\s*원\s*이상[^\n]*무료/);
    let ship = d ? txt(d) : '';
    if (!ship) { const m = t.match(/배송비\s*:?\s*(무료|[\d,]+\s*원)/); ship = m ? m[1] : ''; }
    return { seller: txt(s).split('\n')[0], ship, freeOver: fm ? num(fm[1]) : 0 };
  }

  function extract() {
    const rs = rows();
    const gids = new Map(), groups = {};
    const items = rs.map((r, i) => {
      if (r.group && !gids.has(r.group)) {
        const id = 'g' + gids.size;
        gids.set(r.group, id);
        groups[id] = groupInfo(r.group);
      }
      const row = r.row.querySelector('.c_order_prd_row') || r.row;
      const q = row.querySelector('.input_count_modify, input[type=text], input[type=number], input[type=tel]');
      const priceEl = row.querySelector('.total_price dd') || row.querySelector('.total_price, [class*="total_price"], [class*="price_total"]');
      const prices = ((priceEl ? txt(priceEl) : txt(row)).match(/[\d,]+(?=\s*원)/g) || []).map(num).filter(n => n > 0);
      const opt = row.querySelector('.option, .prd_option, .c_order_prd_option, [class*="option"]');
      const t = txt(r.row);
      const dead = DEAD.test(t);
      return {
        uid: uidOf(r, i), name: nameOf(r), option: opt ? txt(opt).replace(/\s+/g, ' ').slice(0, 120) : '',
        qty: q ? num(q.value) || 1 : 1,
        prices: priceEl ? prices : prices.slice(-2),
        group: r.group ? gids.get(r.group) : '',
        checked: !!(r.box && r.box.checked), disabled: !r.box || r.box.disabled || dead,
        status: dead ? (t.match(DEAD) || [''])[0] : '',
      };
    });
    return { items, groups };
  }

  async function select(uids) {
    const want = new Set(uids);
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    let rs = rows();
    for (let i = 0; i < rs.length; i++) {
      const b = rs[i].box;
      if (b && b.checked && !want.has(uidOf(rs[i], i))) { b.click(); await sleep(250); }
    }
    rs = rows();
    for (let i = 0; i < rs.length; i++) {
      const b = rs[i].box;
      if (b && !b.checked && !b.disabled && want.has(uidOf(rs[i], i))) { b.click(); await sleep(400); }
    }
    await sleep(1500);
    rs = rows();
    const on = rs.map((r, i) => [r.box, uidOf(r, i)]).filter(([b]) => b && b.checked).map(([, u]) => u);
    return { checked: on, missing: [...want].filter(u => !on.includes(u)) };
  }

  function summary() {
    const t = document.body.innerText;
    const m = t.match(/(?:총\s*)?(?:최종\s*)?결제\s*(?:예정\s*)?금액\s*:?\s*([\d,]+)\s*원/);
    return { pay: m ? num(m[1]) : null };
  }

  function scrollBottom() { window.scrollTo(0, document.body.scrollHeight); return true; }
  function scrollTop() { window.scrollTo(0, 0); return true; }

  function estimate() {
    const b = [...document.querySelectorAll('button, a')].find(e => /견적서/.test(e.innerText));
    if (b) { b.click(); return true; }
    return false;
  }

  // 진단(읽기 전용): 화면 구조가 바뀌었을 때 원인 확인용. 상품명·가격·개인정보는 넣지 않음
  function diag() {
    const cls = {};
    for (const el of document.querySelectorAll('[class]')) {
      for (const c of String(el.className).split(/\s+/)) {
        if (/cart|prd|product|order|item|store|seller|price|deliv|option|check|count|qty/i.test(c)) cls[c] = (cls[c] || 0) + 1;
      }
    }
    const boxes = [...document.querySelectorAll('input[type=checkbox]')];
    const rs = rows();
    return {
      url: location.origin + location.pathname, rows: rs.length, how: rs.length ? rs[0].how : '',
      checkboxes: boxes.length,
      checkboxSamples: boxes.slice(0, 12).map(b => ({ id: (b.id || '').replace(/\d/g, 'N').slice(0, 30), name: (b.name || '').slice(0, 30),
        cls: String(b.className).slice(0, 60), valueIsNum: /^\d+$/.test(b.value || ''), parent: String(b.parentElement && b.parentElement.className).slice(0, 60) })),
      productLinks: document.querySelectorAll(PRD_LINK).length,
      classes: Object.entries(cls).sort((a, b) => b[1] - a[1]).slice(0, 80),
    };
  }

  return { state, extract, select, summary, scrollBottom, scrollTop, estimate, diag };
})();
