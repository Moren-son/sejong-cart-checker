/*
 * background.js — 장바구니 대조 프로그램 ↔ 평소 브라우저의 지마켓 장바구니 탭 연결
 *
 * · 이 PC 안(127.0.0.1)의 프로그램에만 연결. 프로그램이 꺼져 있으면 30초마다 조용히 다시 시도
 * · 할 수 있는 일은 아래 COMMANDS 뿐: 장바구니 탭 찾기/열기/새로고침/앞으로, cart.js 의 정해진 함수 실행
 * · 쿠키·비밀번호·다른 사이트는 읽지 않음(권한도 *.gmarket.co.kr 뿐). 결제 버튼은 누르지 않음
 */
const PORT = 47615;
const CART_HOST = 'cart.gmarket.co.kr';
const CART_URL = 'https://cart.gmarket.co.kr/ko/pc/cart/';
const FUNCS = new Set(['state', 'extract', 'summary', 'select', 'scrollBottom', 'scrollTop', 'estimate', 'diag']);

let ws = null;
let cartTabId = null;

function brand() {
  const b = (navigator.userAgentData && navigator.userAgentData.brands || []).map(x => x.brand);
  if (b.some(x => /Edge/.test(x))) return '엣지';
  if (b.some(x => /Whale/.test(x))) return '웨일';
  if (b.some(x => /Chrome/.test(x))) return '크롬';
  return '브라우저';
}

function badge(on) {
  chrome.action.setBadgeText({ text: on ? 'ON' : '' }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ color: '#1f8a5b' }).catch(() => {});
  chrome.action.setTitle({ title: on ? '장바구니 대조: 프로그램과 연결됨' : '장바구니 대조: 프로그램이 꺼져 있음' }).catch(() => {});
}

function send(o) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(o));
}

function connect() {
  if (ws && ws.readyState <= WebSocket.OPEN) return;
  try {
    ws = new WebSocket(`ws://127.0.0.1:${PORT}/cartchecker`);
  } catch (e) {
    ws = null; return;
  }
  ws.onopen = () => {
    badge(true);
    send({ type: 'hello', browser: brand(), version: chrome.runtime.getManifest().version });
  };
  ws.onmessage = async (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch (e) { return; }
    try {
      const result = await handle(m);
      send({ id: m.id, ok: true, result });
    } catch (e) {
      send({ id: m.id, ok: false, error: String((e && e.message) || e) });
    }
  };
  ws.onclose = () => { ws = null; badge(false); };
  ws.onerror = () => {};
}

// ── 장바구니 탭
const isCart = (url) => { try { return new URL(url).hostname === CART_HOST; } catch (e) { return false; } };

async function findCartTab() {
  if (cartTabId !== null) {
    try { return await chrome.tabs.get(cartTabId); } catch (e) { cartTabId = null; }
  }
  const tabs = await chrome.tabs.query({ url: `https://${CART_HOST}/*` });
  if (!tabs.length) return null;
  const t = tabs.find(x => x.active) || tabs[0];
  cartTabId = t.id;
  return t;
}

function waitLoaded(tabId, started, ms = 25000) {
  // started: 이미 새로 불러오기를 시작했으면 true → 'complete' 이벤트만 기다림
  return new Promise((resolve) => {
    let t = null;
    const done = () => { chrome.tabs.onUpdated.removeListener(l); clearTimeout(t); resolve(); };
    const l = (id, info) => { if (id === tabId && info.status === 'complete') done(); };
    chrome.tabs.onUpdated.addListener(l);
    t = setTimeout(done, ms);
    if (!started) chrome.tabs.get(tabId).then(tb => { if (tb.status === 'complete') done(); }).catch(done);
  });
}

async function tabInfo(t) {
  return t ? { url: t.url || '', active: !!t.active, loading: t.status !== 'complete' } : null;
}

async function cartTabOrThrow() {
  const t = await findCartTab();
  if (!t) throw new Error('no_cart_tab');
  if (!isCart(t.url || '')) throw new Error('not_cart:' + (t.url || ''));
  return t;
}

async function handle(m) {
  switch (m.cmd) {
    case 'ping':
      return { pong: true };
    case 'status':
      return { browser: brand(), cart: await tabInfo(await findCartTab()) };
    case 'open': {          // 장바구니 탭이 있으면 그 탭(필요하면 새로고침), 없으면 새 탭
      let t = await findCartTab();
      if (!t) {
        t = await chrome.tabs.create({ url: CART_URL, active: true });
        cartTabId = t.id;
        await waitLoaded(t.id, false);
      } else if (m.reload) {
        const w = waitLoaded(t.id, true);
        if (isCart(t.url || '')) await chrome.tabs.reload(t.id);
        else await chrome.tabs.update(t.id, { url: CART_URL });
        await w;
      } else {
        await waitLoaded(t.id, false);
      }
      return tabInfo(await chrome.tabs.get(t.id));
    }
    case 'call': {
      if (!FUNCS.has(m.fn)) throw new Error('unknown_fn');
      const t = await cartTabOrThrow();
      await chrome.scripting.executeScript({ target: { tabId: t.id }, files: ['cart.js'] });
      const [r] = await chrome.scripting.executeScript({
        target: { tabId: t.id },
        func: (fn, args) => globalThis.__cc[fn](...(args || [])),
        args: [m.fn, m.args || []],
      });
      return r ? r.result : null;
    }
    case 'front': {
      const t = await findCartTab();
      if (t) {
        await chrome.tabs.update(t.id, { active: true });
        await chrome.windows.update(t.windowId, { focused: true });
      }
      return !!t;
    }
    default:
      throw new Error('unknown_cmd');
  }
}

chrome.alarms.create('cartchecker-connect', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(connect);
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.tabs.onUpdated.addListener((id, info, tab) => { if (info.status === 'complete' && isCart(tab.url || '')) connect(); });
chrome.action.onClicked.addListener(() => { connect(); findCartTab().then(t => t
  ? chrome.tabs.update(t.id, { active: true })
  : chrome.tabs.create({ url: CART_URL })); });
badge(false);
connect();
