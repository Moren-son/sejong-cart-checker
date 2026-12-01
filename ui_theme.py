"""
ui_theme.py — 화면 색·그림 (인디고 · 그라데이션)
색을 바꾸려면 C 값만 고치면 된다.
"""

C = {
    "g1": "#1E2560", "g2": "#4950B8",          # 위쪽 띠 그라데이션
    "a": "#3A3F9E", "soft": "#ECEDFA",          # 강조
    "b1": "#4C53C0", "b2": "#353A97",           # 주 단추 그라데이션
    "bg": "#F4F5FB", "bg2": "#EBECF8",          # 바탕 그라데이션
    "ink": "#1E2235", "mu": "#6A6F86",
    "ln": "#DFE1F0", "ln2": "#ECEDF6", "segbg": "#E6E7F4",
    "stepoff": "#A6AADB",
    "ok": "#25805A", "wn": "#B07A12", "bd": "#BF3B3B", "gray": "#8A8FA5",
    "okbg": "#E9F5EE", "okln": "#CFE3D8", "okink": "#24553F",
}

TONE_COLOR = {"ok": C["ok"], "warn": C["wn"], "bad": C["bd"], "gray": C["gray"]}

# 엑셀 ⇄ 장바구니 선 그림 (직접 그린 그림)
ART = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 120" fill="none" stroke-linecap="round" stroke-linejoin="round">
 <rect x="18" y="16" width="80" height="90" rx="9" fill="{C['soft']}" stroke="{C['a']}" stroke-width="2.5"/>
 <rect x="18" y="16" width="80" height="18" rx="9" fill="{C['a']}" fill-opacity=".18"/>
 <path d="M32 48h52M32 62h52M32 76h52M32 90h34" stroke="{C['a']}" stroke-width="2.5" stroke-opacity=".55"/>
 <path d="M58 34v66" stroke="{C['a']}" stroke-width="1.5" stroke-opacity=".3"/>
 <path d="M108 52h26m-7-7 7 7-7 7M134 72h-26m7-7-7 7 7 7" stroke="{C['a']}" stroke-width="2.5" stroke-opacity=".7"/>
 <path d="M146 34h12l9 44h50l8-32h-62" stroke="{C['a']}" stroke-width="3"/>
 <path d="M171 56h44M175 67h36" stroke="{C['a']}" stroke-width="2" stroke-opacity=".35"/>
 <circle cx="176" cy="94" r="6" stroke="{C['a']}" stroke-width="3"/><circle cx="210" cy="94" r="6" stroke="{C['a']}" stroke-width="3"/>
 <circle cx="216" cy="28" r="15" fill="{C['ok']}"/><path d="M209 28l5 5 9-10" stroke="#fff" stroke-width="3"/>
</svg>"""

# 위쪽 띠 오른쪽의 옅은 장바구니·체크 그림
BAND_ART = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="110 0 105 62" fill="none" stroke="white" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
 <path d="M118 14h8l6 30h34l5-21h-42"/><circle cx="138" cy="52" r="4"/><circle cx="162" cy="52" r="4"/>
 <path d="M196 10l4 4 8-9M196 30l4 4 8-9M196 50l4 4 8-9"/></svg>"""

DONE_ICON = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 44 44"><circle cx="22" cy="22" r="20" fill="{C['ok']}"/>
<path d="M13 22l6 6 12-13" stroke="#fff" stroke-width="3.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>"""

QSS = f"""
* {{ font-family:'맑은 고딕','Malgun Gothic','Noto Sans CJK KR',sans-serif; font-size:14px; color:{C['ink']}; }}
#root {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {C['bg']}, stop:1 {C['bg2']}); }}
#root QLabel, #root QWidget#clear {{ background: transparent; }}
#band QLabel {{ background: transparent; color: white; }}
#appName {{ font-size:15px; font-weight:800; }}
#mallBox {{ border:1px solid rgba(255,255,255,.28); border-radius:8px; background: transparent; }}
#mallBox QPushButton {{ border:none; border-radius:6px; padding:4px 11px; font-size:12.5px; font-weight:600; color:{C['stepoff']}; background:transparent; }}
#mallBox QPushButton:checked {{ background:white; color:{C['g1']}; }}
#moreBtn {{ color:white; background:transparent; border:1px solid rgba(255,255,255,.28); border-radius:8px; padding:4px 10px; font-size:15px; font-weight:700; }}
#moreBtn::menu-indicator {{ image:none; width:0; }}
#moreBtn:hover {{ background: rgba(255,255,255,.12); }}
#reportBtn {{ color:white; background:transparent; border:1px solid rgba(255,255,255,.28); border-radius:8px; padding:5px 12px; font-weight:600; }}
#reportBtn:hover {{ background: rgba(255,255,255,.12); }}
#sumLine QLabel {{ font-weight:600; }}
#diffLabel {{ color:{C['mu']}; font-weight:500; }}
#seg {{ background:{C['segbg']}; border-radius:9px; }}
#seg QPushButton {{ border:none; border-radius:7px; padding:6px 14px; font-weight:600; color:{C['mu']}; background:transparent; }}
#seg QPushButton:checked {{ background:white; color:{C['ink']}; }}
#card {{ background:white; border:1px solid {C['ln']}; border-radius:10px; }}
#banner {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {C['okbg']}, stop:1 #F3FAF6); border:1px solid {C['okln']}; border-radius:12px; }}
#banner QLabel {{ color:{C['okink']}; }}
#startTitle {{ font-size:20px; font-weight:800; }}
#startSub, #muted, #detail {{ color:{C['mu']}; }}
#tips QLabel {{ color:{C['mu']}; font-size:13px; }}
QPushButton {{ background:white; border:1px solid #CFD2E6; border-radius:8px; padding:9px 18px; font-weight:600; }}
QPushButton:hover {{ border-color:{C['a']}; color:{C['a']}; }}
QPushButton:disabled {{ color:#B3B6C8; border-color:#E2E4EF; background:#F7F7FB; }}
QPushButton#primary {{ color:white; border:1px solid {C['b2']};
   background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {C['b1']}, stop:1 {C['b2']}); }}
QPushButton#primary:hover {{ color:white; background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #5A61CF, stop:1 #3B41A6); }}
QPushButton#primary:disabled {{ color:white; background:#B8BBDD; border-color:#B8BBDD; }}
QPushButton#link {{ border:none; background:transparent; color:{C['a']}; padding:2px 4px; text-decoration: underline; }}
QTableWidget {{ background:white; border:none; outline:0; selection-background-color:{C['soft']}; }}
QTableWidget::item {{ border-bottom:1px solid {C['ln2']}; padding-left:10px; padding-right:10px; }}
QHeaderView::section {{ background:white; border:none; border-bottom:1px solid {C['ln']}; padding:4px 14px 8px 14px; color:{C['mu']}; font-size:12.5px; font-weight:600; }}
QProgressBar {{ border:none; background:transparent; max-height:3px; }}
QProgressBar::chunk {{ background:{C['b1']}; }}
QMenu {{ background:white; border:1px solid {C['ln']}; padding:4px; }}
QMenu::item {{ padding:7px 22px 7px 14px; border-radius:6px; }}
QMenu::item:selected {{ background:{C['soft']}; color:{C['ink']}; }}
QMenu::separator {{ height:1px; background:{C['ln2']}; margin:4px 8px; }}
QDialog {{ background:{C['bg']}; }}
QListWidget {{ background:white; border:1px solid {C['ln']}; border-radius:8px; }}
QListWidget::item {{ padding:7px; border-bottom:1px solid {C['ln2']}; }}
QListWidget::item:selected {{ background:{C['soft']}; color:{C['ink']}; }}
QLineEdit {{ background:white; border:1px solid {C['ln']}; border-radius:8px; padding:8px 10px; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:2px; }}
QScrollBar::handle:vertical {{ background:#C9CCE2; border-radius:4px; min-height:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
"""
