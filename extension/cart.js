/*
 * cart.js — 지마켓 장바구니 화면에서 원문을 읽고 체크하는 함수 (한 곳에서만 관리)
 *
 * 두 곳에서 같은 파일을 씀
 *   1) 확장 프로그램(평소 쓰는 엣지·크롬): background.js 가 장바구니 탭에 이 파일을 넣고 __cc.<함수>() 호출
 *   2) 전용 브라우저(CDP): core/gmarket.py 가 이 파일 내용 + "__cc.<함수>()" 를 페이지에서 실행
 * 화면 구조 설명은 core/gmarket.py 위쪽 주석 참고. JS는 원문 텍스트만 가져오고, 해석은 파이썬에서 함(테스트 가능하도록).
 * 이 파일에는 화면을 읽고 체크박스를 누르는 것 말고 다른 동작(결제·주소 읽기·서버 전송)을 넣지 말 것.
 */
globalThis.__cc = globalThis.__cc || (() => {
  const itemBoxes = () => [...document.querySelectorAll('input.input__checkbox')]
    .filter(c => /^\d+$/.test(c.id));   // 상품 줄 = 숫자 id(장바구니 고유번호). Seller_·SmileDelivery_·SmileFresh_·item_all_select 같은 묶음 선택은 제외
  const headerText = () => (document.querySelector('header') || {}).innerText || '';

  function state() {
    const t = document.body ? document.body.innerText : '';
    const m = t.match(/전체\s*장바구니 갯수\s*(\d+)/);
    return {
      url: location.href,
      header: m ? parseInt(m[1]) : null,
      rows: itemBoxes().length,
      empty: t.includes('담긴 상품이 없습니다'),
      loading: !!document.querySelector('[class*="loading"], [class*="spinner"]'),
      loginLink: /로그인/.test(headerText()) && !/로그아웃/.test(headerText()),
    };
  }

  function extract() {
    const groups = {};
    const items = itemBoxes().map(c => {
      const li = c.closest('li');
      const g = li && li.parentElement ? li.parentElement.closest('li') : null;
      const sb = g ? g.querySelector('input[id^="Seller_"]') : null;
      const gid = sb ? sb.id : (g ? 'g' + Object.keys(groups).length : '');
      if (g && !(gid in groups)) groups[gid] = g.innerText;
      const q = li ? li.querySelector('input[type=text], input[type=number], input[type=tel]') : null;
      return { uid: c.id, checked: c.checked, disabled: c.disabled,
               text: li ? li.innerText : '', qty: q ? q.value : null, group: gid };
    });
    // 체크박스가 없는 '주문 불가' 상품
    const dead = [...document.querySelectorAll('li')]
      .filter(li => /주문할 수 없습니다/.test(li.innerText) && /상품명/.test(li.innerText)
                    && !li.querySelector('input.input__checkbox:not([id^="Seller"])')
                    && !li.querySelector('li'))
      .map((li, i) => ({ uid: 'na-' + i, checked: false, disabled: true, text: li.innerText, qty: null, group: '' }));
    return { items: items.concat(dead), groups };
  }

  function summary() {
    const t = document.body.innerText;
    const g = (re) => { const m = t.match(re); return m ? parseInt(m[1].replace(/,/g, '')) : null; };
    return {
      pay: g(/총 결제금액\s*([\d,]+)\s*원/),
      count: g(/상품수\s*([\d,]+)\s*개/),
      goods: g(/상품금액\s*([\d,]+)\s*원/),
      discount: g(/할인금액[^\d]*?([\d,]+)\s*원/),
      ship: g(/배송비\s*([\d,]+)\s*원\s*적립/) ?? g(/최종 결제정보[\s\S]*?배송비\s*([\d,]+)\s*원/),
    };
  }

  async function select(uids) {
    const want = new Set(uids);
    const boxes = itemBoxes();
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    for (const c of boxes) { if (c.checked && !want.has(c.id)) { c.click(); await sleep(150); } }
    for (const c of boxes) { if (!c.checked && want.has(c.id) && !c.disabled) { c.click(); await sleep(300); } }
    await sleep(1500);
    const on = boxes.filter(c => c.checked).map(c => c.id);
    return { checked: on, missing: [...want].filter(u => !on.includes(u)) };
  }

  function scrollBottom() { window.scrollTo(0, document.body.scrollHeight); return true; }
  function scrollTop() { window.scrollTo(0, 0); return true; }

  function estimate() {
    const b = [...document.querySelectorAll('button, a')].find(e => /견적서/.test(e.innerText));
    if (b) { b.click(); return true; }
    return false;
  }

  // 진단(읽기 전용): 상품 줄로 보이는데 체크박스 규칙에 안 걸리는 줄을 찾음 — 화면 구조가 바뀌었을 때 원인 확인용
  function diag() {
    const leaf = [...document.querySelectorAll('li')].filter(li => /상품명/.test(li.innerText) && !li.querySelector('li'));
    const missed = leaf.filter(li => !li.querySelector('input.input__checkbox:not([id^="Seller"])'));
    const cls = {};
    for (const c of document.querySelectorAll('input[type=checkbox]')) {
      const k = (c.className || '(없음)') + (c.id ? ' #' + c.id.replace(/\d+/g, 'N').slice(0, 20) : '');
      cls[k] = (cls[k] || 0) + 1;
    }
    const tabs = [...document.querySelectorAll('a, button, [role=tab]')]
      .map(e => (e.innerText || '').replace(/\s+/g, ' ').trim()).filter(t => /^(전체|셀렉티|이마트몰|스타배송|당일배송)\s*\d+$/.test(t));
    return {
      leafItems: leaf.length, missed: missed.length, checkboxKinds: cls, tabs,
      missedSamples: missed.slice(0, 8).map(li => ({
        text: li.innerText.replace(/\s+/g, ' ').slice(0, 90),
        inputs: [...li.querySelectorAll('input')].map(i => `${i.type}.${i.className}#${(i.id || '').slice(0, 12)}`).slice(0, 4),
        sectionHead: ((li.closest('section, [class*=section], [class*=box]') || {}).className || '').toString().slice(0, 60),
      })),
    };
  }

  return { state, extract, summary, select, scrollBottom, scrollTop, estimate, diag };
})();
