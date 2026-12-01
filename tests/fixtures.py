"""테스트용: 실제 장바구니(2026-10)에서 읽은 값으로 만든 가짜 장바구니 HTML과 엑셀"""
import html, json

# (판매자, 배송비 문구, [(상품명 또는 None(옵션줄), 옵션, 수량, [가격들], 주문불가문구)])
CART = [
 ("신세계몰", "배송비무료배송", [("마구야구왕 라이브 야구게임 보드게임","",1,[45690,42500],""),
                               ("스위퍼 헤비듀티 더스터 청소포세트","",1,[30560,28430],"")]),
 ("코리아보드게임즈", "배송비30,000원 이상 구매 시 무료무료배송", [
   ("러시아워 보드게임","",2,[60140,51120],""),("상어 아일랜드 보드게임","",1,[32570,29320],""),
   ("파라오코드 보드게임","",1,[20800,18720],""),("5초 준다 보드게임","",1,[23800,21420],""),
   ("루핑루이 보드게임","",5,[135850,122270],""),("세트","",1,[17390,15660],""),
   ("독수리 눈치싸움 보드게임","",6,[69600,62640],""),("우봉고 미니 포켓몬 외 베스트 보드게임","",5,[58000,52200],""),
   ("스머프 사다리게임 보드게임","",5,[83500,75150],""),("간큐브 GAN356 RS","",3,[69180,62270],""),
   ("우노 카드게임 보드게임","",1,[13510,12160],""),("할리갈리 외 베스트 보드게임","",5,[91250,77480],"")]),
 ("스마트모두다종합상사", "", [("스플렌더 보드게임","색상01 밝은 녹색",1,[41500],"")]),
 ("아이오오몰", "배송비70,000원 이상 구매 시 무료3,500원", [("명인랜드 M-200 체스 단면","",1,[36000],""),
                                                   ("46219 크린랲 크린고무장갑/미니/10개","",1,[28790],"")]),
 ("보드엠팩토리", "배송비50,000원 이상 구매 시 무료3,000원", [("행복한바오밥 오키도키 원정대","",1,[36100,30690],"")]),
 ("(주)조엔", "배송비50,000원 이상 구매 시 무료무료배송", [("페르마/수학보드게임/학습보드게임/사칙연산 수학교구","",1,[36000,32400],""),
                                                   ("조엔 스도쿠 보드게임","",6,[69000,62100],"")]),
 ("예스24도서", "배송비15,000원 이상 구매 시 무료무료배송", [("(예스24배송) 라쿠카라차 / 보드게임(6세이상2~4명)","",1,[64500],""),
   ("(예스24배송) 폭탄돌리기 / 보드게임(5세이상2~12명)","",1,[24500],""),("(예스24배송) 티츄: 블랙 / 보드게임(8세이상4명)","",1,[12800],""),
   ("(예스24배송) 카멜업 2판 / 보드게임","",1,[79200],"")]),
 ("선두젓가락", "배송비3,500원", [("일회용나무젓가락 (백양목) 미포장 알저1000개","",1,[17000,16150],"")]),
 ("썬플러스1", "배송비50,000원 이상 구매 시 무료무료배송", [("12면체 주사위 세트(10개입/보관케이스)","",4,[19200,18240],""),
   ("8면체 주사위 세트(10개입/보관케이스)","",4,[19200],""),("10면체 주사위 세트(10개입/보관케이스)","",4,[19200],""),
   ("20면체 주사위 세트(10개입/보관케이스)","",4,[19200],"")]),
 ("나이스스포츠nicespo", "배송비4,000원", [("가베가족 큰솔가베 14종 2.5cm 엔젤형 KS3014","",1,[321440,291440],"")]),
 ("아스모디코리아", "배송비50,000원 이상 구매 시 무료무료배송", [("이개 누구개 보드게임","",1,[14400],""),("스틱스택","",2,[57600],"")]),
 ("팝콘에듀", "배송비50,000원 이상 구매 시 무료3,000원", [("팝콘게임즈 사운드박스 보드게임 파티 디덕션 패밀리","",1,[31500],"")]),
 ("브레인존", "배송비70,000원 이상 구매 시 무료무료배송", [("(학습교재) 게임올로지 마헤/Mahe 8세 2-7인용","",4,[249480,239480],"")]),
 ("리빙코디", "", [("한샘 핸디 원터치 폴딩 스툴 접이식 간이 의자 발판","핸디 원터치 폴딩스툴 화이트 L (+2,000원)",1,[17900,15220],""),
                   (None,"핸디 원터치 폴딩스툴 차콜 L (+2,000원)",1,[17900,15220],"")]),
 ("바다통상", "배송비50,000원 이상 구매 시 무료3,000원", [("해피타운 휴대용 자석체스(대형)","",1,[12800,10880],"")]),
 ("스타배송", "배송비15,000원 이상 구매 시 무료무료배송", [("에너자이저 알카라인 패밀리팩 건전지 AA 24입x2개","",1,[35800,26140],""),
                                                 ("에너자이저 알카라인 패밀리팩 건전지 AA 24입x2개","",1,[35800,31510],"")]),
 ("늘푸른테크", "", [("롯데 칸쵸 54g x 20개 내 이름을 찾아라 2탄","",1,[],"판매 종료되어 주문할 수 없습니다.")]),
]


def cart_html(delay_ms=1200, discount=None):
    """discount: {판매자명: 할인금액} — 판매자 묶음 할인(쿠폰 등) 흉내"""
    discount = discount or {}
    groups, uid, total_rows = [], 10000, 0
    for gi, (seller, ship, items) in enumerate(CART):
        lis = []
        for (name, opt, qty, prices, dead) in items:
            uid += 1
            body = ["구매할 상품 상세 정보"]
            if name: body += ["상품명:", name]
            if opt: body += ["옵션선택 정보", opt]
            if dead:
                body += [dead, "상품 삭제"]
                cb = ""
            else:
                total_rows += 1
                body += ["상품수량", "<QTY>", "상품 수 1 증가", "상품 수 1 감소", "쿠폰적용", "상품 금액 :"] + [f"{p:,}원" for p in prices] + ["상품 삭제"]
                cb = f'<input type="checkbox" class="input__checkbox sprite__cart" id="{uid}" data-total="{prices[-1]}">'
            inner = "".join(f'<input type="text" value="{qty}">' if b == "<QTY>" else f"<div>{html.escape(b)}</div>" for b in body)
            lis.append(f"<li>{cb}{inner}</li>")
        shipdiv = f"<div>{html.escape(ship)}</div>" if ship else ""
        import re as _re
        _m = _re.search(r"([\d,]+)원 이상 구매 시 무료", ship)
        _free = int(_m.group(1).replace(",", "")) if _m else 0
        _rest = ship[_m.end():] if _m else ship[3:]
        _f = _re.findall(r"([\d,]+)원", _rest) if "무료배송" not in _rest else []
        _fee = int(_f[-1].replace(",", "")) if _f else 0
        groups.append(f'<li data-fee="{_fee}" data-free="{_free}" data-disc="{discount.get(seller, 0)}"><input type="checkbox" class="input__checkbox sprite__cart" id="Seller_{gi}">'
                      f'<div>{html.escape(seller)}</div><div>으로 이동</div><ul>{"".join(lis)}</ul>{shipdiv}'
                      f'<div>{html.escape(seller)}에서 담은 장바구니 상품 소계</div><div class="gsum"></div></li>')
    body = f"<ul id='list'>{''.join(groups)}</ul>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>G마켓 - 장바구니</title></head>
<body><header>홍길동님 로그아웃</header><div>장바구니</div><div>전체</div><div>장바구니 갯수</div><div id="cnt">0</div><div>개</div>
<div><input type="checkbox" class="input__checkbox sprite__cart" id="SmileDelivery_smile"><input type="checkbox" class="input__checkbox sprite__cart" id="SmileFresh_fresh"></div>
<div id="root"><div class="loading">loading</div></div>
<div>최종 결제정보</div><div>총 결제금액</div><div id="pay">0</div><div>원</div><div>상품수</div><div id="pc">0개</div>
<script>
const BODY = {json.dumps(body)};
setTimeout(() => {{
  document.getElementById('root').innerHTML = BODY;
  document.getElementById('cnt').textContent = '{total_rows}';
  document.querySelectorAll('input.input__checkbox').forEach(c => c.addEventListener('change', () => {{
    const on = [...document.querySelectorAll('input.input__checkbox[data-total]')].filter(x => x.checked);
    // 실제 지마켓처럼: 판매자 요약 상자(상품금액 - 할인금액 + 배송비 = 주문금액), 총 결제금액 = 주문금액 합
    let pay = 0;
    document.querySelectorAll('li[data-fee]').forEach(g => {{
      const sub = [...g.querySelectorAll('input[data-total]')].filter(x => x.checked).reduce((a,x)=>a+ +x.dataset.total,0);
      const fee = +g.dataset.fee, free = +g.dataset.free;
      const ship = (sub > 0 && fee && !(free && sub >= free)) ? fee : 0;
      const disc = sub > 0 ? +g.dataset.disc : 0;
      const order = sub - disc + ship;
      pay += order;
      const box = g.querySelector('.gsum');
      box.innerHTML = sub > 0 ? ['상품금액', sub.toLocaleString()+'원', '할인금액', disc.toLocaleString()+'원', '배송비',
                                 ship.toLocaleString()+'원', '주문금액', order.toLocaleString()+'원'].map(t => '<div>'+t+'</div>').join('') : '';
    }});
    document.getElementById('pay').textContent = pay.toLocaleString();
    document.getElementById('pc').textContent = on.length + '개';
  }}));
}}, {delay_ms});
</script></body></html>"""


EXCEL = [  # 품명, 규격, 수량, 단가, 금액  (사용자 엑셀 캡처 기준)
 ("큰솔가베 14종","",1,295440,295440),("루핑루이","5개",1,122270,122270),("할리갈리","5개",1,77480,77480),
 ("폭탄돌리기","",1,24500,24500),("5초준다","",1,21420,21420),("라쿠카라차","",1,64500,64500),
 ("마헤","",4,59870,239480),("스틱스택","",2,28800,57600),("우노","",1,12160,12160),
 ("파라오 코드(배송비 3,000원 별도)","",1,18720,18720),("페르마 연산 게임(무료배송)","",1,36000,36000),
 ("8면체 주사위 10개 세트(무료배송)","",4,4560,18240),("10면체 주사위 10개 세트(무료배송)","",4,4800,19200),
 ("12면체 주사위 10개 세트(무료배송)","",4,4800,19200),("20면체 주사위 10개 세트(무료배송)","",4,4800,19200),
 ("조엔 스도쿠 보드게임(무료배송)","",6,10350,62100),("나무 젓가락(다빈치 다리 만들기용)","",1,17000,17000),
 ("배송비","",1,3500,3500),("러시아워 보드게임(배송비 2,900원 포함)","",2,25560,51120),
 ("행복한바오밥 오키도키 원정대 보드게임","",1,33690,33690),("상어 아일랜드 보드게임","",1,29320,29320),
 ("독수리 눈치싸움 보드게임","",1,10440,10440),("명인랜드 —-200 체스 단면","",1,39500,39500),
 ("마구야구왕 라이브 야구게임 보드게임","",1,42500,42500),("스플랜더 보드게임","",1,41500,41500),
 ("세트(합배송으로 배송비 삭제)","",1,15660,15660),("티츄: 블랙(합배송)","",1,12800,12800),
 ("이개누구개(배송비 3,000원 포함)","",1,14400,14400),("카멜업 2판","",1,79200,79200),
 ("사운드박스(배송비 3,000원 포함)","",1,34500,34500),("독수리 눈치싸움 보드게임","",5,10440,52200),
 ("우봉고 미니 포켓","",5,10440,52200),("스머프 사다리게임 보드게임","",5,15030,75150),("간큐브 GAN356","3개",1,62270,62270),
]


def make_excel(path):
    import xlwt
    wb = xlwt.Workbook(); ws = wb.add_sheet("Sheet1")
    for c, h in enumerate(["품명","규격","수량","단위","예상단가","예상금액","용도"]): ws.write(0, c, h)
    for r, (n, s, q, p, a) in enumerate(EXCEL, start=1):
        ws.write(r, 0, n); ws.write(r, 1, s); ws.write(r, 2, q); ws.write(r, 4, p); ws.write(r, 5, a)
    ws.write(len(EXCEL) + 1, 5, sum(x[4] for x in EXCEL))
    wb.save(path)
