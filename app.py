"""
장바구니 대조 v3.0 — 엑셀 물품내역 ↔ 쇼핑몰 장바구니
흐름: 브라우저 → 엑셀 → 대조(차이 표시) → 장바구니 체크 → 최종 결제금액 엑셀 저장(서식 1시트 + 대조결과 2시트)
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QPointF, QRectF, QRunnable, QSettings, QSize, Qt, QThreadPool, QTimer, QUrl, QUrlQuery, Signal
from PySide6.QtGui import (QAction, QPalette, QActionGroup, QBrush, QColor, QDesktopServices, QIcon, QLinearGradient, QPainter,
                           QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFileDialog, QFrame,
    QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem,
    QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from core import elevenst, gmarket
from core import secure_browser as browser
from core.excel_io import read_excel, resource_path, write_result
from core import report, synonyms, updater
from core.matcher import match, rematch
from core.memory import MatchMemory
from core.models import OK_STATUSES, CartItem, RowResult
from core.settle import is_bought, settle
from core.verify import verify
from ui_theme import ART, BAND_ART, C, DONE_ICON, QSS, TONE_COLOR

APP_NAME = "장바구니 대조"
VERSION = "3.6"
report.VERSION = VERSION
SHORT = {"금액 다름": "금액 다름", "수량 다름": "수량 다름", "확인 필요": "확인 필요", "장바구니에 없음": "없음",
         "구매 불가": "구매 불가", "배송비": "배송비", "일치": "일치", "배송비 포함 일치": "일치", "합산 일치": "일치"}

MALLS = {"gmarket": ("지마켓", gmarket), "11st": ("11번가", elevenst)}   # 위쪽에서 고르는 쇼핑몰

def tone_of(status: str) -> str:
    if status in OK_STATUSES:
        return "ok"
    if status == "배송비":
        return "gray"
    if status in ("장바구니에 없음", "구매 불가"):
        return "bad"
    return "warn"


def won(n) -> str:
    return f"{n:,}" if isinstance(n, int) else ""


def shadow(w: QWidget, blur=28, dy=8, alpha=60):
    e = QGraphicsDropShadowEffect(w)
    e.setBlurRadius(blur); e.setOffset(0, dy); e.setColor(QColor(20, 35, 70, alpha))
    w.setGraphicsEffect(e)


def dot_icon(color: str, size=10) -> QIcon:
    pm = QPixmap(size * 2, size * 2); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color)); p.setPen(Qt.NoPen); p.drawEllipse(QRectF(size * .5, size * .5, size, size)); p.end()
    ic = QIcon(pm); ic.addPixmap(pm, QIcon.Selected); ic.addPixmap(pm, QIcon.Active)
    return ic


# ──────────────────────────────────────────────
# 백그라운드 작업
# ──────────────────────────────────────────────
class _Sig(QObject):
    done = Signal(object)
    fail = Signal(str)
    progress = Signal(str)


class Job(QRunnable):
    def __init__(self, fn, *a, **kw):
        super().__init__()
        self.fn, self.a, self.kw, self.sig = fn, a, kw, _Sig()

    def run(self):
        try:
            if "progress" in self.fn.__code__.co_varnames:
                self.kw["progress"] = self.sig.progress.emit
            val = self.fn(*self.a, **self.kw)
        except Exception as e:  # noqa
            report.log_exception(f"작업 {getattr(self.fn, '__name__', '?')}", e)
            self._emit(self.sig.fail, f"{e}\n\n{traceback.format_exc(limit=3)}" if os.environ.get("CC_DEBUG") else str(e))
            return
        self._emit(self.sig.done, val)

    @staticmethod
    def _emit(sig, val):
        try:
            sig.emit(val)
        except RuntimeError:
            pass                           # 프로그램을 닫는 중(창이 이미 사라짐)


# ──────────────────────────────────────────────
# 위쪽 띠 (그라데이션 + 점 무늬 + 옅은 그림)
# ──────────────────────────────────────────────
class Band(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("band")
        self.setFixedHeight(64)
        self.art = QSvgRenderer(QByteArray(BAND_ART.encode()))

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        g = QLinearGradient(QPointF(0, r.height()), QPointF(r.width(), 0))
        g.setColorAt(0, QColor(C["g1"])); g.setColorAt(1, QColor(C["g2"]))
        p.fillRect(r, g)
        p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 24))
        for y in range(7, r.height(), 14):
            for x in range(7, r.width(), 14):
                p.drawEllipse(QPointF(x, y), .9, .9)
        p.setOpacity(.26)
        h = r.height() * .72
        w = h * 105 / 62
        self.art.render(p, QRectF(r.width() - 236 - w, (r.height() - h) / 2, w, h))
        p.setOpacity(1)
        p.setPen(QPen(QColor(255, 255, 255, 45), 1)); p.drawLine(0, 0, r.width(), 0)


class Step(QAbstractButton):
    """진행 단계 하나: 원 + 글자 (누를 수 있음)"""
    def __init__(self, num: int, text: str):
        super().__init__()
        self.num, self.text_, self.state = num, text, "todo"
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(30)
        f = self.font(); f.setBold(True); self.setFont(f)
        self.setMinimumWidth(30 + self.fontMetrics().horizontalAdvance(text) + 8)

    def set_state(self, s: str):
        self.state = s; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        cy = self.height() / 2
        on, off = QColor("white"), QColor(C["stepoff"])
        if self.underMouse() and self.isEnabled():
            p.setBrush(QColor(255, 255, 255, 22)); p.setPen(Qt.NoPen); p.drawRoundedRect(self.rect(), 8, 8)
        circ = QRectF(2, cy - 10, 20, 20)
        if self.state == "done":
            p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 36)); p.drawEllipse(circ.adjusted(-3, -3, 3, 3))
            p.setBrush(on); p.drawEllipse(circ)
            p.setPen(QPen(QColor(C["g1"]), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(7, cy), QPointF(10.5, cy + 3.5), QPointF(17, cy - 3.5)])
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(on if self.state == "cur" else off, 2 if self.state == "cur" else 1.5))
            p.drawEllipse(circ)
            f = self.font(); f.setPointSizeF(8); p.setFont(f)
            p.drawText(circ, Qt.AlignCenter, str(self.num))
        p.setFont(self.font())
        p.setPen(on if self.state in ("done", "cur") else off)
        p.drawText(QRectF(28, 0, self.width() - 28, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text_)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class KeepColor(QStyledItemDelegate):
    """선택한 줄에서도 판정·차이 글자색 유지"""
    def initStyleOption(self, opt, idx):
        super().initStyleOption(opt, idx)
        fg = idx.data(Qt.ForegroundRole)
        opt.palette.setColor(QPalette.HighlightedText, fg.color() if fg else QColor(C["ink"]))
        opt.palette.setColor(QPalette.Highlight, QColor(C["soft"]))


class Line(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedSize(28, 2)
        self.setStyleSheet(f"background:{C['stepoff']}; border:none;")


# ──────────────────────────────────────────────
# 매칭 바꾸기 창
# ──────────────────────────────────────────────
class PickDialog(QDialog):
    def __init__(self, parent, row: RowResult, cart: list[CartItem], used: set[str]):
        super().__init__(parent)
        self.setWindowTitle("매칭 상품 바꾸기")
        self.resize(720, 520)
        self.cart, self.choice = cart, None
        lay = QVBoxLayout(self); lay.setSpacing(10)
        t = QLabel(f"<b>엑셀 {row.excel.row}행</b> · {row.excel.name} · {row.excel.amount:,}원")
        lay.addWidget(t)
        self.q = QLineEdit(); self.q.setPlaceholderText("상품명·판매자 검색")
        lay.addWidget(self.q)
        self.lst = QListWidget(); lay.addWidget(self.lst)
        for c in cart:
            tag = "  · 다른 행에 사용 중" if c.uid in used else ""
            dead = "  · 구매 불가" if not c.available else ""
            it = QListWidgetItem(f"{c.label}\n    {c.seller} · {c.qty}개 · {c.total:,}원{tag}{dead}")
            it.setData(Qt.UserRole, c.uid)
            self.lst.addItem(it)
            if row.cart and c.uid in row.cart.uids:
                self.lst.setCurrentItem(it)
        self.q.textChanged.connect(self._filter)
        bb = QDialogButtonBox()
        none = bb.addButton("매칭 해제", QDialogButtonBox.DestructiveRole)
        bb.addButton("취소", QDialogButtonBox.RejectRole)
        ok = bb.addButton("이 상품으로", QDialogButtonBox.AcceptRole); ok.setObjectName("primary")
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        none.clicked.connect(self._none)
        self.lst.itemDoubleClicked.connect(lambda *_: self._accept())
        lay.addWidget(bb)

    def _filter(self, t):
        t = t.strip().lower()
        for i in range(self.lst.count()):
            it = self.lst.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    def _accept(self):
        it = self.lst.currentItem()
        if it:
            uid = it.data(Qt.UserRole)
            self.choice = next(c for c in self.cart if c.uid == uid)
            self.accept()

    def _none(self):
        self.choice = "none"; self.accept()


# ──────────────────────────────────────────────
# 메인 창
# ──────────────────────────────────────────────
class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("CartChecker", "CartChecker")
        self.pool = QThreadPool.globalInstance()
        self._jobs: set = set()
        # 평소 쓰는 엣지·크롬(확장 프로그램)과 연결하는 통로 — 연결되면 그 브라우저의 로그인된 장바구니를 그대로 씀
        self.bridge = browser.bridge.get()
        self.bridge.start()
        self._ext_was = False
        self.session = browser.BrowserSession.load() or browser.attach_existing()
        self.browsers = browser.find_browsers()
        self.excel_paths: list[Path] = []     # 예산 하나 = 엑셀 파일 하나
        self.excel_rows = []
        self.cart: list[CartItem] = []
        self.results: list[RowResult] = []
        self.filter = "all"                   # 탭 없이 한 목록(확인할 줄이 위쪽)
        self.cart_checked = False
        self.screen_pay: int | None = None   # 체크 후 장바구니 화면의 총 결제금액
        self.mismatches: list | None = None  # 체크 후 장바구니 최종 금액 ↔ 엑셀 대조 결과(None = 아직 확인 안 함)
        self.memory = MatchMemory()          # 표에서 직접 고친 매칭(다음 대조 때 먼저 반영)
        self.mall = self.settings.value("mall", "gmarket")   # 위쪽에서 고른 쇼핑몰: gmarket / 11st
        if self.mall not in MALLS:
            self.mall = "gmarket"

        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(QIcon(str(resource_path("assets/icon.ico"))))
        self.resize(1180, 780); self.setMinimumSize(980, 640)
        self.setAcceptDrops(True)

        root = QWidget(); root.setObjectName("root"); self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)

        # ── 위쪽 띠
        band = Band(); v.addWidget(band)
        hb = QHBoxLayout(band); hb.setContentsMargins(24, 0, 20, 0); hb.setSpacing(10)
        logo = QSvgWidget(); logo.load(QByteArray(
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><rect width="20" height="20" rx="5" fill="white"/>'
            b'<path d="M5.5 10.2l3 3 6-6.4" stroke="#1E2560" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'))
        logo.setFixedSize(20, 20)
        name = QLabel(APP_NAME); name.setObjectName("appName")
        hb.addWidget(logo); hb.addWidget(name); hb.addStretch(1)
        self.steps = [Step(1, "브라우저"), Step(2, "엑셀"), Step(3, "대조"), Step(4, "체크·저장")]
        acts = [self.open_browser, self.pick_excel, self.run_compare, self.select_in_cart]
        for i, (s, fn) in enumerate(zip(self.steps, acts)):
            s.clicked.connect(fn)
            hb.addWidget(s)
            if i < 3:
                hb.addWidget(Line())
        hb.addStretch(1)
        mall = QFrame(); mall.setObjectName("mallBox"); mall.setFixedHeight(34)
        ml = QHBoxLayout(mall); ml.setContentsMargins(2, 2, 2, 2); ml.setSpacing(2)
        self.mall_btns = QButtonGroup(self)
        self.mall_btn: dict[str, QPushButton] = {}
        for key, (label, _mod) in MALLS.items():
            b = QPushButton("G마켓" if key == "gmarket" else label); b.setCheckable(True); b.setChecked(key == self.mall)
            b.setToolTip(f"{label} 장바구니와 대조해요")
            b.clicked.connect(lambda _=False, k=key: self.set_mall(k))
            self.mall_btns.addButton(b); ml.addWidget(b); self.mall_btn[key] = b
        hb.addWidget(mall)
        rb = QPushButton("문제 신고"); rb.setObjectName("reportBtn"); rb.setCursor(Qt.PointingHandCursor)
        rb.setToolTip("오류 보고 파일을 만들어 담당자에게 보내요")
        rb.clicked.connect(lambda: self.send_report())
        hb.addWidget(rb)
        more = QToolButton(); more.setObjectName("moreBtn"); more.setText("⋯"); more.setPopupMode(QToolButton.InstantPopup)
        more.setMenu(self.build_menu()); more.setToolTip("설정·도구")
        hb.addWidget(more)

        self.busy = QProgressBar(); self.busy.setRange(0, 0); self.busy.setTextVisible(False); self.busy.setFixedHeight(3)
        self.busy.setVisible(False)
        v.addWidget(self.busy)

        body = QWidget(); body.setObjectName("clear"); v.addWidget(body, 1)
        bv = QVBoxLayout(body); bv.setContentsMargins(24, 18, 24, 16); bv.setSpacing(12)

        # 완료/안내 띠
        self.banner = QFrame(); self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner); bl.setContentsMargins(16, 10, 16, 10); bl.setSpacing(12)
        ic = QSvgWidget(); ic.load(QByteArray(DONE_ICON.encode())); ic.setFixedSize(36, 36)
        self.banner_text = QLabel(); self.banner_text.setWordWrap(True)
        bl.addWidget(ic); bl.addWidget(self.banner_text, 1)
        self.banner.hide()
        bv.addWidget(self.banner)

        self.stack = QStackedWidget(); bv.addWidget(self.stack, 1)
        self.stack.addWidget(self.build_start())
        self.stack.addWidget(self.build_result())

        self.setStyleSheet(QSS)
        self.refresh()
        self._ext_timer = QTimer(self); self._ext_timer.timeout.connect(self._watch_ext); self._ext_timer.start(1500)

    # ── 메뉴
    def build_menu(self) -> QMenu:
        m = QMenu(self)
        bm = m.addMenu("사용할 브라우저")
        grp = QActionGroup(self)
        last = self.settings.value("browser", "")
        for i, label in enumerate(self.browsers):
            a = QAction(label, bm, checkable=True)
            a.setChecked(label == last or (not last and i == 0))
            a.triggered.connect(lambda _=False, l=label: self.settings.setValue("browser", l))
            grp.addAction(a); bm.addAction(a)
        if not self.browsers:
            bm.addAction("크롬·엣지·웨일을 찾지 못했어요").setEnabled(False)
        m.addAction("브라우저 열기", self.open_browser)
        m.addAction("평소 브라우저 연결 설치 방법…", self.ext_help)
        m.addAction("견적서 열기", self.estimate)
        m.addSeparator()
        m.addAction("엑셀 다시 고르기 (여러 개 가능)", self.pick_excel)
        m.addAction("예산 엑셀 추가…", lambda: self.pick_excel(add=True))
        m.addSeparator()
        keep = QAction("로그인 상태 유지 (개인 PC)", m, checkable=True)
        keep.setChecked(browser.SecurityPolicy.load().keep_login)
        keep.toggled.connect(self.set_keep_login); m.addAction(keep)
        m.addAction("로그인 정보 지우기", self.clear_login)
        m.addSeparator()
        m.addAction("동의어 사전 열기 (같은 물건 다른 이름)…", self.open_synonyms)
        m.addAction("매칭 기억 지우기", self.clear_memory)
        m.addSeparator()
        m.addAction("문제 신고 (오류 보고 보내기)…", lambda: self.send_report())
        m.addAction("진단 파일 만들기 (개인정보 제외)", self.diagnostics)
        m.addAction("로그 폴더 열기", lambda: self.open_dir(browser.LOG_DIR))
        m.addSeparator()
        m.addAction("업데이트 확인", lambda: self.check_update(manual=True))
        m.addAction("사용 방법", self.help)
        return m

    # ── 시작 화면
    def build_start(self) -> QWidget:
        card = QFrame(); card.setObjectName("card"); shadow(card)
        lay = QVBoxLayout(card); lay.setContentsMargins(30, 30, 30, 30); lay.setSpacing(6)
        lay.addStretch(2)
        art = QSvgWidget(); art.load(QByteArray(ART.encode())); art.setFixedSize(300, 150)
        lay.addWidget(art, 0, Qt.AlignHCenter)
        lay.addSpacing(12)
        self.s_title = QLabel(); self.s_title.setObjectName("startTitle"); self.s_title.setAlignment(Qt.AlignCenter)
        self.s_sub = QLabel(); self.s_sub.setObjectName("startSub"); self.s_sub.setAlignment(Qt.AlignCenter)
        self.s_sub.setWordWrap(True)
        lay.addWidget(self.s_title); lay.addWidget(self.s_sub)
        lay.addSpacing(12)
        row = QHBoxLayout(); row.addStretch(1)
        self.s_btn2 = QPushButton(); self.s_btn = QPushButton(); self.s_btn.setObjectName("primary")
        self.s_btn.setMinimumWidth(150)
        row.addWidget(self.s_btn2); row.addWidget(self.s_btn); row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(20)
        tips = QWidget(); tips.setObjectName("tips"); tl = QHBoxLayout(tips); tl.setSpacing(26)
        tl.addStretch(1)
        for n, t in [(1, "브라우저에서 로그인"), (2, "엑셀 넣기"), (3, "장바구니와 대조"), (4, "체크하고 결제 엑셀 저장")]:
            tl.addWidget(QLabel(f"<b style='color:{C['ink']}'>{n}</b> {t}"))
        tl.addStretch(1)
        lay.addWidget(tips)
        lay.addStretch(3)
        self.s_btn.clicked.connect(lambda: self._start_action(self.s_btn))
        self.s_btn2.clicked.connect(lambda: self._start_action(self.s_btn2))
        return card

    def _start_action(self, b: QPushButton):
        {"excel": self.pick_excel, "add": lambda: self.pick_excel(add=True), "browser": self.open_browser,
         "run": self.run_compare}.get(b.property("act"), lambda: None)()

    # ── 결과 화면
    def build_result(self) -> QWidget:
        w = QWidget(); w.setObjectName("clear")
        lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(12)
        sl = QHBoxLayout(); sl.setSpacing(22)
        sw = QWidget(); sw.setObjectName("sumLine"); sw.setLayout(sl)
        self.n_ok, self.n_warn, self.n_bad = QLabel(), QLabel(), QLabel()
        for lb in (self.n_ok, self.n_warn, self.n_bad):
            sl.addWidget(lb)
        sl.addStretch(1)
        self.diff = QLabel(); self.diff.setObjectName("diffLabel"); self.diff.setTextFormat(Qt.RichText)
        sl.addWidget(self.diff)
        lay.addWidget(sw)

        top = QHBoxLayout()
        self.list_note = QLabel(); self.list_note.setObjectName("muted")
        top.addWidget(self.list_note); top.addStretch(1)
        self.b_rerun = QPushButton("다시 대조"); self.b_rerun.clicked.connect(self.run_compare)
        self.b_other = QPushButton("다른 엑셀"); self.b_other.clicked.connect(self.pick_excel)
        top.addWidget(self.b_other); top.addWidget(self.b_rerun)
        lay.addLayout(top)

        card = QFrame(); card.setObjectName("card"); shadow(card)
        cl = QVBoxLayout(card); cl.setContentsMargins(4, 12, 4, 4)
        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(["", "판정", "품명", "엑셀", "장바구니", "차이"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setShowGrid(False); self.tbl.setWordWrap(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows); self.tbl.setSelectionMode(QAbstractItemView.SingleSelection)
        # 품명·엑셀 금액 칸만 직접 고칠 수 있음(두 번 누르기 / F2) — 엑셀 파일을 다시 열지 않아도 되게
        self.tbl.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.tbl.setFocusPolicy(Qt.NoFocus)
        self.tbl.verticalHeader().setDefaultSectionSize(46)
        self.tbl.setIconSize(QSize(20, 20))
        h = self.tbl.horizontalHeader()
        for i, wdt in enumerate([40, 128, 300, 120, 120, 100]):
            self.tbl.setColumnWidth(i, wdt)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        for i in (3, 4, 5):
            self.tbl.horizontalHeaderItem(i).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for i in (0, 1, 2):
            self.tbl.horizontalHeaderItem(i).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setHighlightSections(False)
        self.tbl.setItemDelegate(KeepColor(self.tbl))
        self.tbl.itemChanged.connect(self.item_changed)
        self.tbl.cellDoubleClicked.connect(lambda r, c: None if c in (2, 3) else self.change_match(r))
        self.tbl.itemSelectionChanged.connect(self.show_detail)
        self.tbl.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self.row_menu)
        cl.addWidget(self.tbl)
        lay.addWidget(card, 1)

        dl = QHBoxLayout(); dl.setSpacing(10)
        self.detail = QLabel(""); self.detail.setObjectName("detail"); self.detail.setTextFormat(Qt.RichText)
        self.detail.setWordWrap(True)
        self.b_confirm = QPushButton("이 상품이 맞아요"); self.b_confirm.setCursor(Qt.PointingHandCursor)
        self.b_confirm.setToolTip("제안된 상품으로 확정해요(다음 대조부터 기억). 그다음 [N줄 다시 체크]를 누르세요")
        self.b_confirm.clicked.connect(self.confirm_suggestion); self.b_confirm.hide()
        dl.addWidget(self.detail, 1); dl.addWidget(self.b_confirm)
        lay.addLayout(dl)

        foot = QHBoxLayout()
        self.totals = QLabel(); self.totals.setObjectName("muted")
        foot.addWidget(self.totals, 1)
        self.b_save = QPushButton("결제 엑셀 저장"); self.b_save.clicked.connect(self.save)
        self.b_check = QPushButton("장바구니에 체크"); self.b_check.setObjectName("primary"); shadow(self.b_check, 14, 4, 90)
        self.b_check.clicked.connect(self.select_in_cart)
        foot.addWidget(self.b_save); foot.addWidget(self.b_check)
        lay.addLayout(foot)
        return w

    # ── 상태 갱신
    def _watch_ext(self):
        """확장이 붙거나 떨어지면 화면 갱신(작업 중에는 건드리지 않음)"""
        now = self.bridge.connected()
        if now != self._ext_was:
            self._ext_was = now
            if now and self.mall == "gmarket":
                self.settings.setValue("ext_seen", True)
                self.status(f"{self.bridge.session().label}와 연결됐어요. 그 브라우저의 로그인된 장바구니를 그대로 써요.")
            if not self.busy.isVisible():
                self.refresh()

    def alive(self) -> bool:
        if self.mall == "gmarket" and self.bridge.connected():   # 평소 브라우저 확장은 지마켓 전용
            if not getattr(self.session, "via_extension", False):
                self.session = self.bridge.session()
            return True
        if getattr(self.session, "via_extension", False):
            self.session = None
        ok = bool(self.session and browser.is_alive(self.session.port))
        if not ok:
            # 예전 실행.bat 등으로 이미 디버그 모드 크롬이 떠 있으면 그 창을 그대로 사용
            self.session = browser.attach_existing()
            ok = self.session is not None
        return ok

    def refresh(self):
        alive, has_x, has_r = self.alive(), bool(self.excel_rows), bool(self.results)
        st = ["done" if alive else "cur",
              "done" if has_x else ("cur" if alive else "todo"),
              "done" if has_r else ("cur" if alive and has_x else "todo"),
              "done" if self.cart_checked else ("cur" if has_r else "todo")]
        for s, x in zip(self.steps, st):
            s.set_state(x)
        self.steps[2].setEnabled(alive and has_x)
        self.steps[3].setEnabled(alive and has_r)
        self.stack.setCurrentIndex(1 if has_r else 0)
        if not has_r:
            self._fill_start(alive, has_x)
        else:
            self.b_check.setEnabled(alive)
            self.b_rerun.setEnabled(alive)

    def _fill_start(self, alive: bool, has_x: bool):
        def setb(b, text, act, show=True):
            b.setText(text); b.setProperty("act", act); b.setVisible(show)
        if not has_x:
            self.s_title.setText("물품내역 엑셀을 여기에 끌어다 놓으세요")
            self.s_sub.setText(".xls, .xlsx 모두 돼요. 예산이 여러 개면 파일을 여러 개 한꺼번에 넣으세요.")
            setb(self.s_btn, "엑셀 선택", "excel")
            setb(self.s_btn2, "브라우저 열기", "browser", not alive)
        else:
            total = sum(r.amount for r in self.excel_rows)
            n = len(self.excel_paths)
            self.s_title.setText((f"예산 {n}개 · " if n > 1 else "") + f"{len(self.excel_rows)}개 품목을 불러왔어요 · {total:,}원")
            names = " · ".join(
                f"{p.stem}({sum(r.amount for r in self.excel_rows if r.source == str(p)):,}원)" if n > 1 else p.name
                for p in self.excel_paths)
            if alive:
                where = (f"{self.session.label}(로그인된 그대로)와 연결돼 있어요." if getattr(self.session, "via_extension", False)
                         else f"열린 브라우저에서 {self.mall_label}에 로그인했다면")
                self.s_sub.setText(f"{names}\n{where} 대조를 시작하세요. 다른 예산 엑셀을 끌어다 놓으면 추가돼요.")
                setb(self.s_btn, "장바구니 읽고 대조", "run")
            else:
                self.s_sub.setText(f"{names}\n평소 쓰는 엣지·크롬에 '장바구니 대조 연결'을 설치했다면 그 브라우저를 켜 두세요(자동으로 연결돼요).\n"
                                   "설치 전이면 [브라우저 열기]로 대조 전용 브라우저를 열고 지마켓에 로그인하세요."
                                   if self.mall == "gmarket" else
                                   f"{names}\n[브라우저 열기]로 대조 전용 브라우저를 열고 11번가에 로그인하세요(처음 한 번).")
                setb(self.s_btn, "브라우저 열기", "browser")
            setb(self.s_btn2, "예산 엑셀 추가", "add")

    def show_banner(self, text: str | None):
        self.banner.setVisible(bool(text))
        if text:
            self.banner_text.setText(text)

    # ── 공통 작업 실행
    def run_job(self, fn, done, *a, msg="작업 중…", modal: str | None = None, **kw):
        """modal: 문구를 주면 끝날 때까지 이 프로그램 위에 안내 창을 띄워 다른 버튼을 못 누르게 함
        (다른 프로그램은 그대로 쓸 수 있음)"""
        self.busy.show(); self.status(msg)
        for s in self.steps:
            s.setEnabled(False)
        dlg = None
        if modal:
            dlg = QProgressDialog(modal, None, 0, 0, self)
            dlg.setWindowTitle(APP_NAME); dlg.setWindowModality(Qt.WindowModal)
            dlg.setMinimumDuration(0); dlg.setMinimumWidth(420)
            dlg.setWindowFlag(Qt.WindowCloseButtonHint, False)
            dlg.show()
        j = Job(fn, *a, **kw); j.setAutoDelete(False); self._jobs.add(j)

        def fin(cb, val):
            if dlg:
                dlg.close(); dlg.deleteLater()
            self._jobs.discard(j); self.busy.hide()
            for s in self.steps:
                s.setEnabled(True)
            cb(val); self.refresh()
        j.sig.progress.connect(self.status, Qt.QueuedConnection)
        j.sig.done.connect(lambda r: fin(done, r), Qt.QueuedConnection)
        j.sig.fail.connect(lambda e: fin(self.error, e), Qt.QueuedConnection)
        self.pool.start(j)

    def status(self, m: str):
        if self.stack.currentIndex() == 1:
            self.totals.setText(m)
        else:
            self.s_sub.setText(m)

    def error(self, text: str):
        if "로그인" in text:
            self.show_banner(None)
        report.trail(f"오류 창: {text.strip().splitlines()[0][:80] if text.strip() else ''}")
        self.ask_report(text, QMessageBox.Warning)
        self.update_summary()

    def ask_report(self, text: str, icon=QMessageBox.Warning):
        """오류 안내 + [오류 보고 보내기] 버튼"""
        box = QMessageBox(icon, APP_NAME, text, QMessageBox.Ok, self)
        rb = box.addButton("오류 보고 보내기…", QMessageBox.ActionRole)
        box.exec()
        if box.clickedButton() is rb:
            self.send_report(text)

    # ── 문제 신고
    def report_sections(self, reason: str = "") -> dict[str, list[str]]:
        r = self.results
        counts: dict[str, int] = {}
        for x in r:
            counts[x.status] = counts.get(x.status, 0) + 1
        try:
            alive = self.alive()
        except Exception:
            alive = False
        sec = {
            "보고 이유": [reason or "(사용자가 [문제 신고]를 누름)"],
            "프로그램 상태": [
                f"화면: {'대조 결과' if self.stack.currentIndex() == 1 else '시작'}",
                f"브라우저: {'열림' if alive else '닫힘'} · 선택 {self.settings.value('browser', '') or '(기본)'}"
                f" · 찾은 브라우저 {', '.join(self.browsers) or '없음'}",
                f"엑셀: {len(self.excel_paths)}개 파일, {len(self.excel_rows)}줄",
                f"장바구니: {len(self.cart)}개 상품 · 체크 완료 {self.cart_checked} · 화면 총 결제 {self.screen_pay}",
                f"대조 결과: {len(r)}줄 " + ", ".join(f"{k} {v}" for k, v in counts.items()),
                f"금액 불일치: {'확인 전' if self.mismatches is None else len(self.mismatches)}건",
                f"동의어 사전: {len(synonyms.get().terms)}낱말",
                f"매칭 기억: {len(self.memory)}건",
            ],
        }
        if r:
            sec["대조 결과 표 (행 · 판정 · 엑셀 품명 · 엑셀 금액 → 장바구니 상품 · 장바구니 금액 · 근거 · 설명)"] = [
                f"{x.excel.row} · {x.status} · {x.excel.name[:40]} · {x.excel.amount:,} → "
                f"{(x.cart.label[:50] if x.cart else '-')} · {x.cart_amount:,} · {x.via or '글자'}{'·직접' if x.manual else ''} · {x.note}"
                for x in r[:400]]
        if self.mismatches:
            sec["최종 금액 불일치"] = [m.text() for m in self.mismatches]
        return sec

    def send_report(self, reason: str = ""):
        report.trail("문제 신고")
        try:
            path = report.make_report(VERSION, self.report_sections(reason))
        except Exception as e:  # noqa
            report.log_exception("오류 보고 만들기", e)
            QMessageBox.warning(self, APP_NAME, f"오류 보고 파일을 만들지 못했어요.\n{e}")
            return
        QApplication.clipboard().setText(report.REPORT_TO)
        box = QMessageBox(QMessageBox.Information, "문제 신고",
                          f"오류 보고 파일을 만들었어요.\n\n{path.name}\n(위치: {path.parent})\n\n"
                          f"이 파일을 메일에 첨부해서 {report.REPORT_TO} 로 보내 주세요.\n"
                          "(받는 주소는 복사해 두었어요 — 붙여넣기 하면 돼요)\n\n"
                          "로그인 정보·비밀번호는 들어 있지 않아요.", QMessageBox.NoButton, self)
        gm = box.addButton("Gmail로 보내기", QMessageBox.AcceptRole)
        ml = box.addButton("메일 프로그램으로", QMessageBox.ActionRole)
        fo = box.addButton("파일 위치 열기", QMessageBox.ActionRole)
        box.addButton("닫기", QMessageBox.RejectRole)
        box.exec()
        subject = f"[장바구니 대조 v{VERSION}] 오류 보고"
        body = report.mail_body(path.name, VERSION)
        clicked = box.clickedButton()
        if clicked is gm:
            u = QUrl("https://mail.google.com/mail/"); q = QUrlQuery()
            for k, v in (("view", "cm"), ("fs", "1"), ("to", report.REPORT_TO), ("su", subject), ("body", body)):
                q.addQueryItem(k, v)
            u.setQuery(q); QDesktopServices.openUrl(u)
        elif clicked is ml:
            u = QUrl(f"mailto:{report.REPORT_TO}"); q = QUrlQuery()
            q.addQueryItem("subject", subject); q.addQueryItem("body", body)
            u.setQuery(q); QDesktopServices.openUrl(u)
        elif clicked is not fo:
            return
        self.reveal(path)                # 첨부할 파일이 선택된 탐색기 창

    def reveal(self, path: Path):
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", str(path)])
        except Exception:
            self.open_dir(path.parent)

    # ── 쇼핑몰 고르기
    @property
    def shop(self):
        return MALLS[self.mall][1]

    @property
    def mall_label(self) -> str:
        return MALLS[self.mall][0]

    def set_mall(self, key: str):
        """위쪽 [G마켓 | 11번가] — 한 번에 한 쇼핑몰씩 대조. 바꾸면 대조 결과만 지우고 엑셀은 그대로 둠"""
        if key == self.mall or self.busy.isVisible():
            self.mall_btn[self.mall].setChecked(True)      # 작업 중에는 바꾸지 않음
            return
        report.trail(f"쇼핑몰 바꾸기 → {key}")
        self.mall = key
        self.mall_btn[key].setChecked(True)
        self.settings.setValue("mall", key)
        if getattr(self.session, "via_extension", False):
            self.session = None                  # 11번가는 대조 전용 브라우저로
        self.results, self.cart, self.cart_checked = [], [], False
        self.screen_pay, self.mismatches = None, None
        self.show_banner(None)
        self.refresh()
        self.status(f"{self.mall_label} 장바구니와 대조해요. "
                    + ("[장바구니 읽고 대조]를 누르세요." if self.alive() and self.excel_rows else
                       "[브라우저 열기]를 눌러 장바구니를 열어 주세요." if not self.alive() else "물품내역 엑셀을 넣어 주세요."))

    def open_dedicated(self):
        """대조 전용 브라우저(이미 열려 있으면 그 창에 탭 추가)로 지금 쇼핑몰 장바구니 열기"""
        if not self.browsers:
            QMessageBox.warning(self, APP_NAME, "크롬·엣지·웨일을 찾지 못했어요."); return
        label = self.settings.value("browser", "") or next(iter(self.browsers))
        if label not in self.browsers:
            label = next(iter(self.browsers))

        def done(s):
            self.session = s
            self.refresh()
            self.status(f"{s.label}에 {self.mall_label} 장바구니를 열었어요. 처음이면 그 창에서 {self.mall_label}에 로그인하세요.")
        self.run_job(browser.launch, done, label, self.browsers[label], self.shop.CART_URL, msg=f"{label} 여는 중…")

    # ── 1. 브라우저
    def open_browser(self):
        report.trail(f"브라우저 열기 ({self.mall})")
        if self.mall != "gmarket":
            return self.open_dedicated()
        if self.bridge.connected():
            # 평소 브라우저에 장바구니 탭이 있으면 그 탭을 앞으로, 없으면 새 탭(로그인은 그 브라우저 그대로)
            def opened(info):
                self.session = self.bridge.session(); self.refresh()
                url = (info or {}).get("url", "")
                self.status("지마켓 로그인이 필요해요. 열린 창에서 로그인하세요." if gmarket._login_url(url)
                            else f"{self.session.label}의 장바구니 탭을 열었어요.")

            def go():
                info = self.bridge.call("open", timeout=45, reload=False)
                self.bridge.call("front", timeout=5)
                return info
            self.run_job(go, opened, msg="장바구니 탭 여는 중…")
            return
        if not self.browsers:
            QMessageBox.warning(self, APP_NAME, "크롬·엣지·웨일을 찾지 못했어요."); return
        label = self.settings.value("browser", "") or next(iter(self.browsers))
        if label not in self.browsers:
            label = next(iter(self.browsers))
        if self.settings.value("ext_seen", False, type=bool):
            # 확장을 설치한 PC: 평소 브라우저를 그냥(전용 프로필 없이) 장바구니 주소로 열고, 확장이 붙기를 기다림
            def wait_ext(exe):
                import subprocess
                subprocess.Popen([exe, gmarket.CART_URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                t = time.time()
                while time.time() - t < 15 and not self.bridge.connected():
                    time.sleep(0.3)
                return self.bridge.connected()

            def after(ok):
                if ok:
                    self.session = self.bridge.session(); self.refresh()
                    self.status(f"{self.session.label}에 장바구니를 열었어요. 로그인이 안 돼 있으면 그 창에서 한 번만 로그인하세요.")
                else:
                    self.status("평소 브라우저에서 확장 프로그램이 응답하지 않아요. ⋯ → [평소 브라우저 연결 설치 방법]을 확인하세요.")
            self.run_job(wait_ext, after, self.browsers[label], msg=f"{label}에서 장바구니 여는 중…")
            return

        def done(s):
            self.session = s
            if not self.results:
                self.status(f"{s.label}에 장바구니 탭을 추가했어요. 로그인이 안 돼 있으면 그 창에서 로그인하세요."
                            if s.external else "브라우저를 열었어요. 처음이면 그 창에서 지마켓에 로그인하세요.")
        self.run_job(browser.launch, done, label, self.browsers[label], gmarket.CART_URL, msg=f"{label} 여는 중…")

    def set_keep_login(self, on: bool):
        p = browser.SecurityPolicy.load(); p.keep_login = on; p.save()
        QMessageBox.information(self, APP_NAME, "로그인 상태 유지: 켜짐" if on else
                                "공용 PC 모드: 브라우저를 닫으면 로그인 정보가 지워져요.\n다음에 브라우저를 열 때부터 적용돼요.")

    def clear_login(self):
        if QMessageBox.question(self, APP_NAME, "대조 전용 브라우저의 로그인 정보를 모두 지울까요?\n"
                                "평소 쓰는 크롬·엣지 로그인은 그대로예요.") != QMessageBox.Yes:
            return
        browser.clear_login_data(); self.session = None; self.refresh()

    # ── 2. 엑셀
    def pick_excel(self, add: bool = False):
        start = self.settings.value("excel_dir", str(Path.home() / "Desktop"))
        ps, _ = QFileDialog.getOpenFileNames(self, "물품내역 엑셀 선택 (예산이 여러 개면 여러 개 선택)", start,
                                             "엑셀 (*.xls *.xlsx)")
        if ps:
            self.load_excels(ps, add=add)

    def load_excel(self, p: str):
        self.load_excels([p])

    def load_excels(self, paths: list[str], add: bool = False):
        """예산 엑셀 여러 개 읽기. add=True 면 이미 넣은 파일에 더함(같은 파일은 건너뜀)"""
        report.trail(f"엑셀 {'추가' if add else '불러오기'} {len(paths)}개 ({', '.join(Path(x).suffix for x in paths)})")
        keep = list(self.excel_paths) if add else []
        rows = [r for r in self.excel_rows if Path(r.source) in keep]
        errs = []
        for p in paths:
            p = Path(p)
            if p in keep:
                continue
            try:
                rows += read_excel(p)
                keep.append(p)
            except Exception as e:
                errs.append(f"{p.name}: {e}")
        if errs:
            QMessageBox.warning(self, APP_NAME, "읽지 못한 파일이 있어요.\n\n" + "\n".join(errs))
        if not keep:
            return
        self.excel_paths, self.excel_rows, self.results, self.cart_checked = keep, rows, [], False
        self.screen_pay, self.mismatches = None, None
        self.settings.setValue("excel_dir", str(keep[-1].parent))
        self.show_banner(None)
        self.refresh()

    @property
    def multi(self) -> bool:
        return len(self.excel_paths) > 1

    def budget_name(self, source: str) -> str:
        return Path(source).stem

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        ps = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith((".xls", ".xlsx"))]
        if ps:
            # 대조 전이면 이미 넣은 예산에 더하고, 대조 결과가 있으면 새로 시작
            self.load_excels(ps, add=not self.results)

    # ── 3. 대조
    def run_compare(self):
        report.trail("대조")
        if not (self.alive() and self.excel_rows):
            return

        def read_and_match(target, progress=None):
            items, st = shop.read_cart(target, progress=progress)
            browser.save_login(self.session)       # 장바구니를 읽었다 = 로그인 상태 → 다음에 새로 띄울 때 복원
            return items, match(rows, items, memory=self.memory)

        rows = list(self.excel_rows)
        shop = self.shop

        def done(res):
            items, self.results = res
            self.cart = items
            self.cart_checked, self.screen_pay, self.mismatches = False, None, None
            self.show_rows()
            # 대조가 끝나면 바로 장바구니에 체크(버튼 누를 필요 없음) → 체크 못 한 품목 보고
            QTimer.singleShot(0, lambda: self.select_in_cart(auto=True))
        self.run_job(read_and_match, done, self.session, msg="장바구니 불러오는 중…")

    def issue_count(self) -> int:
        return sum(tone_of(r.status) in ("warn", "bad") for r in self.results)

    def show_rows(self):
        rs = self.results
        # 한 목록: 없음(빨강) → 확인(노랑) → 일치(초록) → 배송비, 같은 색 안에서는 엑셀 순서
        order = {"bad": 0, "warn": 1, "ok": 2}
        rows = sorted(enumerate(rs), key=lambda x: (order.get(tone_of(x[1].status), 3), x[0]))
        self.tbl.blockSignals(True); self.tbl.setRowCount(0)
        for i, r in rows:
            n = self.tbl.rowCount(); self.tbl.insertRow(n)
            t = tone_of(r.status); col = QColor(TONE_COLOR[t])
            chk = QTableWidgetItem(); chk.setData(Qt.UserRole, i)
            if r.cart and r.cart.available:
                chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                chk.setCheckState(Qt.Checked if r.buy else Qt.Unchecked)
                chk.setToolTip("장바구니에서 체크할지")
            else:
                chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            st = QTableWidgetItem(dot_icon(TONE_COLOR[t]), SHORT.get(r.status, r.status))
            st.setForeground(QBrush(col)); f = st.font(); f.setBold(True); st.setFont(f)
            bud = self.budget_name(r.excel.source)
            nm = QTableWidgetItem(f"[{bud}] {r.excel.name}" if self.multi else r.excel.name)
            tip = (f"예산 {bud} · " if self.multi else "") + f"엑셀 {r.excel.row}행 · {r.excel.name} · {r.excel.qty}개"
            if r.cart:
                tip += f"\n장바구니: {r.cart.label}\n판매자: {r.cart.seller} · {r.cart.qty}개"
            if r.note:
                tip += f"\n{r.note}"
            nm.setToolTip(tip)
            ex = QTableWidgetItem(won(r.excel.amount))
            for it in (st, nm, ex):
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            if not r.excel.is_shipping:
                for it in (nm, ex):
                    it.setFlags(it.flags() | Qt.ItemIsEditable)
                ex.setToolTip("두 번 누르면 엑셀 금액을 고칠 수 있어요")
            if r.excel.edited:
                for it in (nm, ex):
                    f = it.font(); f.setItalic(True); it.setFont(f)
            ca = QTableWidgetItem(won(r.cart_amount) if r.cart else "—")
            if not r.cart:
                ca.setForeground(QBrush(QColor(C["mu"])))
            d = r.diff if r.cart else 0
            df = QTableWidgetItem(f"{d:+,}" if d else "")
            if d:
                df.setForeground(QBrush(QColor(C["bd"] if d > 0 else C["ok"])))
                f = df.font(); f.setBold(True); df.setFont(f)
            for it in (ex, ca, df):
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for it in (ca, df):
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            for c, it in enumerate((chk, st, nm, ex, ca, df)):
                it.setData(Qt.UserRole, i)
                self.tbl.setItem(n, c, it)
        self.tbl.blockSignals(False)
        self.detail.setText(""); self.b_confirm.hide()
        self.update_summary()

    def update_summary(self):
        rs = self.results
        if not rs:
            return
        cnt = {k: sum(tone_of(r.status) == k for r in rs) for k in ("ok", "warn", "bad")}
        dot = lambda k: f"<span style='color:{TONE_COLOR[k]}; font-size:16px'>●</span>"
        self.n_ok.setText(f"{dot('ok')} 일치 {cnt['ok']}")
        self.n_warn.setText(f"{dot('warn')} 확인 {cnt['warn']}")
        self.n_bad.setText(f"{dot('bad')} 없음 {cnt['bad']}")
        s = settle(rs, self.screen_pay)
        bought = {u for r in rs if is_bought(r) for u in r.cart.uids}
        dc = C["bd"] if s.diff > 0 else C["ok"] if s.diff < 0 else C["ink"]
        self.diff.setText(f"최종 결제 <span style='color:{C['ink']}; font-size:18px; font-weight:800'>{s.pay:,}원</span>"
                          + (f"  ·  <b style='color:{C['bd']}'>⚠ 품의 초과</b> <span style='color:{C['bd']}; font-size:18px; font-weight:800'>{s.over:,}원</span>"
                             if s.over else
                             f"  ·  엑셀과 차이 <span style='color:{dc}; font-size:18px; font-weight:800'>{s.diff:+,}원</span>"))
        txt = f"엑셀 {s.excel_total:,}원  →  상품 {s.goods:,}원 + 배송비 {s.ship:,}원 = {s.pay:,}원  (체크한 줄 기준)"
        if s.screen_pay is not None:
            txt += f"  ·  {self.mall_label} 화면 {s.screen_pay:,}원" + (f" (차이 {s.screen_diff:+,}원)" if s.screen_diff else " ✓")
        if self.multi:
            parts = []
            for p in self.excel_paths:
                b = settle(rs, source=str(p))
                parts.append(f"{p.stem} {b.pay:,}원({b.diff:+,})")
            txt += "\n예산별 결제: " + "  ·  ".join(parts)
        self.totals.setText(txt)
        n_issue = cnt["warn"] + cnt["bad"]
        n_sugg = sum(r.via == "suggest" for r in rs)
        self.list_note.setText(f"전체 {len(rs)}줄" + (f" · 확인할 줄 {n_issue}개가 위쪽에 있어요" if n_issue else "")
                               + (f" · 비슷한 상품 제안 {n_sugg}개(체크 안 됨)" if n_sugg else ""))
        n_buy = len(bought)
        self.b_check.setText(f"{n_buy}줄 다시 체크")
        if self.cart_checked:
            pass
        elif n_issue == 0:
            self.show_banner("<b>확인할 품목이 없어요.</b>  모든 품목이 장바구니와 맞아요. 장바구니에 체크하고 결과를 저장하세요.")
        else:
            self.show_banner(None)

    def selected(self) -> RowResult | None:
        it = self.tbl.currentItem()
        return self.results[it.data(Qt.UserRole)] if it else None

    def show_detail(self):
        r = self.selected()
        self.b_confirm.setVisible(bool(r and r.via == "suggest" and r.cart))
        if r is None:
            self.detail.setText(""); return
        cart = f"{r.cart.label} <span style='color:{C['mu']}'>({r.cart.seller})</span>" if r.cart else "찾지 못함"
        note = f" · {r.note}" if r.note else ""
        bud = f"예산 {self.budget_name(r.excel.source)} · " if self.multi else ""
        self.detail.setText(f"{bud}엑셀 {r.excel.row}행 → 장바구니 상품: <b style='color:{C['ink']}'>{cart}</b>{note}"
                            f"  <span style='color:{C['a']}'>· 품명·엑셀 금액을 두 번 누르면 고치기, 판정·장바구니 칸을 두 번 누르면 상품 바꾸기</span>")

    def confirm_suggestion(self):
        """'확인 필요'(가장 비슷한 상품 제안) → 사용자가 맞다고 확정: 직접 지정 매칭 + 매칭 기억 + 금액 판정"""
        r = self.selected()
        if r is None or r.via != "suggest" or r.cart is None:
            return
        report.trail(f"제안 확정 (엑셀 {r.excel.row}행)")
        self.set_match(r, r.cart)
        self.status(f"엑셀 {r.excel.row}행을 '{r.cart.name[:20]}'(으)로 확정했어요. [N줄 다시 체크]를 누르면 장바구니에 반영돼요.")

    def item_changed(self, it: QTableWidgetItem):
        if it.column() in (2, 3):
            QTimer.singleShot(0, lambda r=self.results[it.data(Qt.UserRole)], c=it.column(), t=it.text(): self.edit_excel(r, c, t))
        elif it.column() == 0:
            self.buy_toggled(it)

    def edit_excel(self, r: RowResult, col: int, text: str):
        """표에서 품명(2)·엑셀 금액(3)을 직접 고침 → 그 줄만 다시 대조(다른 줄의 매칭은 그대로)"""
        e = r.excel
        if col == 2:
            text = text.strip()
            bud = f"[{self.budget_name(e.source)}] "
            if self.multi and text.startswith(bud):
                text = text[len(bud):].strip()
            if not text or text == e.name:
                self.show_rows(); return
            report.trail(f"품명 수정 (엑셀 {e.row}행)")
            if not e.edited:
                e.orig_name, e.orig_amount = e.name, e.amount
            e.name = text
        else:
            digits = "".join(ch for ch in text if ch.isdigit())
            if not digits or int(digits) == e.amount:
                self.show_rows(); return
            report.trail(f"금액 수정 (엑셀 {e.row}행)")
            if not e.edited:
                e.orig_name, e.orig_amount = e.name, e.amount
            e.amount = int(digits)
            e.price = e.amount // e.qty if e.qty else e.amount
        e.edited = True
        self.rematch_row(r)
        self.cart_checked, self.screen_pay, self.mismatches = False, None, None
        self.show_rows()
        self.status(f"엑셀 {e.row}행을 고쳐서 다시 대조했어요: {r.status}. 저장하는 결과 엑셀에도 고친 값이 들어가요.")

    def rematch_row(self, r: RowResult):
        """고친 한 줄만 다시 대조: 직접 고른 상품은 그대로 두고 금액만 다시 판정, 아니면 남은 상품에서 다시 찾기"""
        if r.manual and r.cart is not None:
            rematch(r, r.cart)
        else:
            used = {u for x in self.results if x.cart and x is not r and x.via != "suggest" for u in x.cart.uids}
            free = [c for c in self.cart if c.uid not in used]
            new = match([r.excel], free, memory=self.memory)[0]
            for k in ("cart", "status", "note", "score", "cart_amount", "buy", "manual", "via", "syn"):
                setattr(r, k, getattr(new, k))
            if r.cart is not None:            # 다른 줄에 '제안'으로 걸려 있던 같은 상품은 제안 취소
                for x in self.results:
                    if x is not r and x.via == "suggest" and x.cart is r.cart:
                        x.cart, x.via, x.buy, x.cart_amount = None, "", False, 0
                        x.status, x.note = "장바구니에 없음", "제안했던 상품을 다른 줄에서 가져가 제안 취소"
        e = r.excel
        was = []
        if e.orig_name != e.name:
            was.append(f"원래 품명 '{e.orig_name}'")
        if e.orig_amount != e.amount:
            was.append(f"원래 금액 {e.orig_amount:,}원")
        if was:
            r.note = ("직접 수정(" + ", ".join(was) + ") · " + r.note).strip(" ·")

    def buy_toggled(self, it: QTableWidgetItem):
        r = self.results[it.data(Qt.UserRole)]
        r.buy = it.checkState() == Qt.Checked
        self.cart_checked, self.screen_pay, self.mismatches = False, None, None
        self.update_summary()

    def row_menu(self, pos):
        it = self.tbl.itemAt(pos)
        if not it:
            return
        r = self.results[it.data(Qt.UserRole)]
        m = QMenu(self)
        if not r.excel.is_shipping:
            m.addAction("품명 고치기", lambda: self.tbl.editItem(self.tbl.item(it.row(), 2)))
            m.addAction("엑셀 금액 고치기", lambda: self.tbl.editItem(self.tbl.item(it.row(), 3)))
        m.addAction("매칭 상품 바꾸기…", lambda: self.change_match(it.row()))
        if r.cart:
            m.addAction("매칭 해제", lambda: self.set_match(r, None))
        m.exec(self.tbl.viewport().mapToGlobal(pos))

    def change_match(self, table_row: int):
        it = self.tbl.item(table_row, 2)
        if not it or not self.cart:
            return
        r = self.results[it.data(Qt.UserRole)]
        if r.excel.is_shipping:
            return
        used = {u for x in self.results if x.cart and x is not r and x.via != "suggest" for u in x.cart.uids}   # 제안(확인 전)은 비어 있는 것으로
        dlg = PickDialog(self, r, self.cart, used)
        if dlg.exec() and dlg.choice:
            self.set_match(r, None if dlg.choice == "none" else dlg.choice)

    def set_match(self, r: RowResult, item: CartItem | None):
        """표에서 직접 바꾼 매칭 → 적용하고 기억(고른 상품 = 맞음, 원래 상품 = 아님)"""
        old = r.cart
        report.trail(f"매칭 {'해제' if item is None else '변경'} (엑셀 {r.excel.row}행)")
        if old is not None and old is not item:
            self.memory.reject(r.excel.name, old)
        if item is not None:
            self.memory.remember(r.excel.name, item)
        self.memory.save()
        if item is not None:                 # 다른 줄에 '제안'으로 걸려 있던 같은 상품은 제안 취소
            for x in self.results:
                if x is not r and x.via == "suggest" and x.cart is item:
                    x.cart, x.via, x.buy, x.cart_amount = None, "", False, 0
                    x.status, x.note = "장바구니에 없음", "제안했던 상품을 다른 줄에서 골라 제안 취소"
        rematch(r, item)
        self.cart_checked, self.screen_pay, self.mismatches = False, None, None
        self.show_rows()

    def open_synonyms(self):
        """사용자 동의어 파일(%LOCALAPPDATA%/CartChecker/동의어.txt)을 메모장으로 — 없으면 예시와 함께 만듦"""
        p = browser.APP_DIR / "동의어.txt"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# 같은 물건을 부르는 다른 이름을 한 줄에 쉼표로 적어 주세요. 저장 후 프로그램을 다시 켜면 반영돼요.\n"
                         "# 예)  칠판지우개, 보드지우개\n", encoding="utf-8-sig")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def clear_memory(self):
        if QMessageBox.question(self, APP_NAME, f"직접 고친 매칭 기억 {len(self.memory)}건을 지울까요?") == QMessageBox.Yes:
            self.memory.clear()

    # ── 4. 체크·저장
    def mismatch_texts(self) -> list[str] | None:
        """None = 아직 장바구니 최종 금액과 맞춰 보지 않음, [] = 모두 일치"""
        return None if self.mismatches is None else [m.text() for m in self.mismatches]

    def warn_mismatch(self):
        """장바구니 최종 금액과 엑셀이 다르면 건별로 경고"""
        mm = self.mismatches or []
        if not mm:
            return
        QApplication.beep()
        lines = [f"· {m.text()}" for m in mm[:25]] + ([f"… 외 {len(mm) - 25}건"] if len(mm) > 25 else [])
        QMessageBox.warning(self, f"{APP_NAME} — 최종 금액 불일치",
                            "장바구니에서 실제로 결제될 금액과 결과 엑셀이 달라요 (최종가격으로만 사야 해요).\n\n"
                            + "\n".join(lines) +
                            f"\n\n{self.mall_label} 화면에서 해당 건(쿠폰·할인·배송비·체크 상태)을 확인하고 [다시 대조]를 눌러 주세요.")
        self.show_banner(self.banner_text.text() +
                         f"<br><b style='color:{C['bd']}'>⚠ 장바구니 최종 금액과 엑셀이 다른 건 {len(mm)}개</b> — "
                         + "; ".join(m.what for m in mm[:5]))

    def confirm_mismatch_save(self) -> bool:
        if self.mismatches is None:
            return QMessageBox.question(
                self, APP_NAME, "아직 장바구니 최종 금액과 맞춰 보지 않았어요(체크 전 계산값).\n"
                "[다시 체크]로 확인한 뒤 저장하는 걸 권해요. 그래도 저장할까요?") == QMessageBox.Yes
        if self.mismatches:
            return QMessageBox.question(
                self, APP_NAME, f"장바구니 최종 금액과 다른 건이 {len(self.mismatches)}개 있어요.\n"
                "결과 엑셀 2번 시트에 표시해서 저장할까요?") == QMessageBox.Yes
        return True

    def over_budgets(self, screen_pay=None) -> list[tuple[str, object]]:
        """품의금액을 넘는 예산 목록 [(이름, Settlement)] — 예산이 하나면 전체 기준"""
        if self.multi:
            sts = [(p.stem, settle(self.results, source=str(p))) for p in self.excel_paths]
        else:
            sts = [(self.excel_paths[0].stem, settle(self.results, screen_pay))]
        return [(n, s) for n, s in sts if s.over]

    def warn_over(self, screen_pay=None) -> bool:
        """품의금액 초과 경고 창(소리). 초과가 있으면 True"""
        over = self.over_budgets(screen_pay)
        st = settle(self.results, screen_pay)
        won = st.won_digit_lines()
        if not over and not won:
            return False
        QApplication.beep()
        msg = []
        for name, s in over:
            msg.append(f"■ {name}: 품의 {s.excel_total:,}원 → 결제 {s.pay:,}원,  {s.over:,}원 초과")
            msg += [f"   · {w}" for w in s.over_reasons()[:15]]
        if won:
            msg.append("■ 금액에 원 단위가 있는 줄(확인 필요): " + ", ".join(f"{l.name} {l.amount:,}원" for l in won[:10]))
        title = "품의금액 초과" if over else "원 단위 확인"
        QMessageBox.warning(self, f"{APP_NAME} — {title}",
                            ("품의금액보다 많아요. 이대로는 결제할 수 없어요.\n\n" if over else "") + "\n".join(msg) +
                            ("\n\n품목을 빼거나(맨 왼쪽 체크 해제) 다른 상품으로 바꾼 뒤 [다시 체크]를 누르세요." if over else ""))
        return bool(over)

    def unchecked_report(self, missing: list[str]) -> list[str]:
        """체크하지 못한 엑셀 품목과 이유"""
        miss = set(missing)
        out = []
        for r in self.results:
            if r.excel.is_shipping:
                continue
            bud = f"[{self.budget_name(r.excel.source)}] " if self.multi else ""
            if not is_bought(r):
                why = {"장바구니에 없음": "장바구니에서 못 찾음", "구매 불가": "구매 불가 상품"}.get(r.status, r.status)
                if r.cart and r.cart.available and not r.buy:
                    why = f"{r.status} — 표에서 맨 왼쪽 체크하면 다시 체크돼요"
                out.append(f"· {bud}{r.excel.name} ({r.excel.amount:,}원): {why}")
            elif any(u in miss for u in r.cart.uids):
                out.append(f"· {bud}{r.excel.name}: 장바구니 화면에서 체크되지 않음")
        return out

    def select_in_cart(self, auto: bool = False):
        """auto=True: 대조 직후 자동 체크(확인 질문 없음)"""
        report.trail(f"장바구니 체크 ({'자동' if auto else '버튼'})")
        if not self.results or not self.alive():
            return
        uids = sorted({u for r in self.results if is_bought(r) for u in r.cart.uids})   # 옵션 묶음은 줄 전부
        if not uids:
            rep = self.unchecked_report([])
            QMessageBox.information(self, APP_NAME, "장바구니에 체크할 품목이 없어요.\n\n" + "\n".join(rep[:20])); return
        if not auto and QMessageBox.question(
                self, APP_NAME, f"장바구니에서 {len(uids)}줄을 다시 체크할게요.\n"
                "다른 상품의 체크는 해제돼요. 결제는 브라우저에서 직접 하세요.") != QMessageBox.Yes:
            return

        def done(res):
            # 체크 후 다시 읽은 배송비·금액 반영 → 최종 결제금액 계산 → 화면 총 결제금액과 비교
            gmarket.refresh_cart_info(self.results, res.get("items") or [])
            browser.save_login(self.session)
            pay, miss = (res.get("summary") or {}).get("pay"), res.get("missing") or []
            self.screen_pay = pay
            self.cart_checked = not miss
            st = settle(self.results, pay)
            rep = self.unchecked_report(miss)
            txt = (f"<b>장바구니에 {len(res.get('checked', []))}줄을 체크했어요.</b>  "
                   f"최종 결제 {st.pay:,}원 (상품 {st.goods:,} + 배송비 {st.ship:,}) · "
                   f"엑셀 {st.excel_total:,}원과 차이 {st.diff:+,}원. ")
            if pay is not None:
                txt += (f"{self.mall_label} 화면 금액과 같아요. " if not st.screen_diff else
                        f"<br><b>{self.mall_label} 화면 총 결제금액은 {pay:,}원이에요 ({st.screen_diff:+,}원).</b> "
                        "쿠폰·배송비 조건을 확인하세요. ")
            if rep:
                txt += f"<br><b>체크하지 못한 품목 {len(rep)}개</b> — 표 위쪽의 노랑·빨강 줄을 확인하세요."
            txt += "  결과 엑셀은 [결제 엑셀 저장]을 누르면 만들어져요. 결제는 브라우저에서 직접 하세요."
            self.show_banner(txt)
            self.show_rows()
            self.warn_over(pay)
            # 최종가격 확인: 장바구니(체크 후) 최종 금액 ↔ 결과 엑셀
            self.mismatches = verify(self.results, st, pay, res.get("groups"), res.get("items"), miss)
            self.warn_mismatch()
        self.run_job(self.shop.select_items, done, self.session, uids, msg="장바구니에서 체크하는 중…",
                     modal=f"장바구니에서 {len(uids)}개 상품을 선택 중입니다…\n\n"
                           "다른 프로그램은 써도 돼요.\n"
                           "브라우저의 장바구니 화면만 누르거나 닫지 마세요.")

    def save(self):
        report.trail("결제 엑셀 저장")
        if not self.results:
            return
        if self.multi:
            return self.save_multi()
        src = self.excel_paths[0]
        default = src.parent / f"물품내역_결제_{src.stem}.xls"
        p, _ = QFileDialog.getSaveFileName(self, "결과 저장", str(default), "엑셀 97-2003 (*.xls)")
        if not p:
            return
        try:
            st = settle(self.results, self.screen_pay)
            if not self.confirm_mismatch_save():
                return
            out = write_result(src, self.results, st, p, mismatches=self.mismatch_texts())
        except PermissionError:
            QMessageBox.warning(self, APP_NAME, "파일이 엑셀에서 열려 있어요. 닫고 다시 저장해 주세요."); return
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"저장하지 못했어요: {e}"); return
        b = QMessageBox(self); b.setWindowTitle(APP_NAME)
        b.setText(f"저장했어요.\n{out}\n\n최종 결제금액 {st.pay:,}원 (엑셀과 차이 {st.diff:+,}원)\n"
                  "1번 시트: 물품내역 서식(구매 줄 + 배송비) · 2번 시트: 대조결과")
        op = b.addButton("파일 열기", QMessageBox.AcceptRole); b.addButton("닫기", QMessageBox.RejectRole)
        b.exec()
        if b.clickedButton() is op:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out)))

    def save_multi(self):
        """예산별로 결과 파일 하나씩: 물품내역_결제_<원래 파일 이름>.xls"""
        report.trail("결제 엑셀 저장(예산별)")
        if not self.confirm_mismatch_save():
            return
        start = self.settings.value("save_dir", str(self.excel_paths[0].parent))
        d = QFileDialog.getExistingDirectory(self, f"예산 {len(self.excel_paths)}개 결과를 저장할 폴더", start)
        if not d:
            return
        self.settings.setValue("save_dir", d)
        total = settle(self.results, self.screen_pay)
        names = [Path(d) / f"물품내역_결제_{p.stem}.xls" for p in self.excel_paths]
        dup = [n.name for n in names if n.exists()]
        if dup and QMessageBox.question(self, APP_NAME, "같은 이름의 파일이 있어요. 덮어쓸까요?\n\n" + "\n".join(dup)) != QMessageBox.Yes:
            return
        done, lines = [], []
        for src, out in zip(self.excel_paths, names):
            try:
                st = settle(self.results, self.screen_pay, source=str(src))
                write_result(src, self.results, st, out, overall=total, mismatches=self.mismatch_texts())
                done.append(out)
                lines.append(f"· {src.stem}: {st.pay:,}원 (상품 {st.goods:,} + 배송비 {st.ship:,}, 엑셀과 차이 {st.diff:+,})")
            except PermissionError:
                lines.append(f"· {src.stem}: 저장 실패 — {out.name} 파일이 엑셀에서 열려 있어요")
            except Exception as e:
                lines.append(f"· {src.stem}: 저장 실패 — {e}")
        b = QMessageBox(self); b.setWindowTitle(APP_NAME)
        b.setText(f"예산 {len(done)}/{len(names)}개 결과를 저장했어요.\n{d}\n\n" + "\n".join(lines) +
                  f"\n\n전체 최종 결제금액 {total.pay:,}원 (엑셀 합계 {total.excel_total:,}원, 차이 {total.diff:+,}원)")
        op = b.addButton("폴더 열기", QMessageBox.AcceptRole); b.addButton("닫기", QMessageBox.RejectRole)
        b.exec()
        if b.clickedButton() is op:
            self.open_dir(Path(d))

    def estimate(self):
        if not self.alive():
            QMessageBox.information(self, APP_NAME, "먼저 브라우저를 열어 주세요."); return
        self.run_job(self.shop.open_estimate, lambda ok: None if ok else
                     QMessageBox.information(self, APP_NAME, "견적서 버튼을 찾지 못했어요."),
                     self.session, msg="견적서 여는 중…")

    def diagnostics(self):
        if not self.alive():
            QMessageBox.information(self, APP_NAME, "먼저 브라우저를 열고 로그인해 주세요."); return
        self.run_job(self.shop.save_diagnostics, lambda p: (
            QMessageBox.information(self, APP_NAME, f"진단 파일을 만들었어요(주소·연락처 등 제외).\n{p}"),
            self.open_dir(p.parent)), self.session, msg="진단 정보 모으는 중…")

    # ── 자동 업데이트 (core/updater.py)
    def check_update(self, manual: bool = False):
        if not updater.UPDATE_REPO:
            if manual:
                QMessageBox.information(self, APP_NAME, "업데이트 저장소가 설정되지 않았어요(core/updater.py 의 UPDATE_REPO).")
            return
        j = Job(updater.check, VERSION); j.setAutoDelete(False); self._jobs.add(j)

        def got(info):
            self._jobs.discard(j)
            if info:
                self.offer_update(info)
            elif manual:
                QMessageBox.information(self, APP_NAME, f"지금 버전({VERSION})이 최신이에요.")
        j.sig.done.connect(got, Qt.QueuedConnection)
        j.sig.fail.connect(lambda e: self._jobs.discard(j), Qt.QueuedConnection)
        self.pool.start(j)

    def offer_update(self, info: dict):
        notes = f"\n\n바뀐 점:\n{info['notes']}" if info.get("notes") else ""
        if QMessageBox.question(self, APP_NAME, f"새 버전 {info['version']}이(가) 있어요 (지금 {VERSION}).\n"
                                f"지금 업데이트할까요? 프로그램이 잠깐 닫혔다가 다시 열려요.{notes}") != QMessageBox.Yes:
            return
        dst = updater.install_dir()
        if dst is None:
            QMessageBox.information(self, APP_NAME, "개발용(파이썬)으로 실행 중이라 설치는 하지 않아요."); return
        report.trail(f"업데이트 {VERSION} → {info['version']}")

        def done(new_dir):
            updater.apply(new_dir, dst)
            QApplication.quit()
        self.run_job(updater.download, done, info, msg="업데이트 받는 중…", modal=f"새 버전 {info['version']}을(를) 받고 있어요…")

    def ext_help(self):
        """확장 프로그램 설치 안내 + 폴더 열기"""
        d = ext_dir()
        st = (f"지금 연결됨: {self.bridge.session().label}" if self.bridge.connected() else
              "지금은 연결돼 있지 않아요." + (f" ({self.bridge.error})" if self.bridge.error else ""))
        QMessageBox.information(self, APP_NAME,
            "평소 쓰는 엣지·크롬에 '장바구니 대조 연결'을 한 번만 설치하면,\n"
            "매일 로그인할 필요 없이 이미 로그인된 브라우저의 장바구니에서 바로 대조·체크해요.\n\n"
            "설치 (브라우저마다 한 번)\n"
            "  1. 엣지: 주소창에 edge://extensions  /  크롬: chrome://extensions\n"
            "  2. '개발자 모드' 켜기\n"
            "  3. [압축 풀린 확장 로드](엣지: [압축을 푼 항목 로드]) → 곧 열리는 폴더 선택\n"
            "  4. 퍼즐 모양 아이콘에서 '장바구니 대조 연결'을 고정하면, 연결될 때 ON 표시가 보여요\n\n"
            "※ 폴더를 옮기거나 지우면 확장이 꺼지니 그대로 두세요.\n"
            "※ 확장은 지마켓 장바구니 화면만 읽고 체크해요. 쿠키·비밀번호는 읽지 않고, 결제는 하지 않아요.\n\n" + st)
        self.open_dir(d)

    def open_dir(self, d: Path):
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def help(self):
        doc = manual_path()
        if doc.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(doc)))
            return
        QMessageBox.information(self, "사용 방법", (
            "위쪽 [G마켓 | 11번가]에서 쇼핑몰을 고른 뒤 단계를 차례로 누르면 돼요(한 번에 한 쇼핑몰씩).\n\n"
            "① 브라우저: 대조 전용 창이 열려요. 처음 한 번 그 쇼핑몰에 로그인하세요(11번가는 전용 창에서만 돼요).\n"
            "② 엑셀: 물품내역 엑셀을 고르거나 창에 끌어다 놓으세요.\n"
            "③ 대조: 장바구니를 읽어 한 목록으로 보여줘요(확인할 줄이 위쪽).\n"
            "    · 줄을 두 번 누르면 매칭 상품을 바꿀 수 있어요.\n"
            "    · 맨 왼쪽 체크로 구매할 줄을 고르세요.\n"
            "④ 체크·저장: 장바구니에서 해당 품목을 체크하고, 바뀐 배송비와 총 결제금액을 다시 읽어\n"
            "    최종 결제금액 엑셀(물품내역 서식)을 저장해요. 결제는 직접 하세요.\n\n"
            "공용 PC라면 ⋯ 메뉴에서 '로그인 상태 유지'를 꺼 주세요."))

    def closeEvent(self, e):
        self.bridge.stop()
        if getattr(self.session, "via_extension", False):
            pass                           # 평소 브라우저는 그대로 둠
        elif self.alive() and self.session.external:
            browser.close(self.session)    # 사용자가 연 크롬은 닫지 않음(연결 정보만 정리)
        elif self.alive():
            r = QMessageBox.question(self, APP_NAME, "대조 전용 브라우저도 닫을까요?\n(결제 중이면 '아니요')",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if r == QMessageBox.Cancel:
                e.ignore(); return
            if r == QMessageBox.Yes:
                browser.close(self.session)       # 닫기 전에 로그인 저장
            else:
                browser.save_login(self.session)  # 브라우저는 열어 둠 — 나중에 직접 닫아도 다음에 복원
        e.accept()


def ext_dir() -> Path:
    """확장 프로그램 폴더: 배포판은 exe 옆 '브라우저 연결(확장)', 개발 중에는 extension/"""
    if getattr(sys, "frozen", False):
        d = Path(sys.executable).resolve().parent / "브라우저 연결(확장)"
        if d.exists():
            return d
    return resource_path("extension")


def manual_path() -> Path:
    """exe 옆의 사용설명서.html (개발 중에는 docs/)"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "사용설명서.html"
    return Path(__file__).resolve().parent / "docs" / "사용설명서.html"


def install_error_hooks():
    """예상 못 한 오류 → errors.log + [오류 보고 보내기] 창 (프로그램은 계속)"""
    import threading

    def on_error(t, e, tb):
        report.log_exception("예상 못 한 오류", e)
        w = next((x for x in QApplication.topLevelWidgets() if isinstance(x, Main)), None)
        if w is not None:
            try:
                w.ask_report(f"예상 못 한 오류가 생겼어요.\n{e}\n\n[오류 보고 보내기]를 누르면 담당자에게 보낼 파일을 만들어요.",
                             QMessageBox.Critical)
            except Exception:
                pass
    sys.excepthook = on_error
    threading.excepthook = lambda a: report.log_exception(f"스레드 {a.thread.name if a.thread else ''}", a.exc_value)


def first_run_checks(w: "Main"):
    """exe로 처음 실행할 때: 압축 안에서 실행했는지 확인, 바탕화면 바로가기 만들기"""
    if not getattr(sys, "frozen", False):
        return
    exe = Path(sys.executable).resolve()
    import re
    # 탐색기에서 zip 속 exe를 더블클릭하면 %TEMP%\Temp1_<zip 이름>.zip\ 에 임시로 풀어 실행함(나중에 지워짐)
    if re.search(r"\\Temp\d+_[^\\]*\.zip\\", str(exe), re.I) or ".zip\\" in str(exe).lower():
        QMessageBox.warning(w, APP_NAME, "압축 파일 안에서 바로 실행한 것 같아요.\n\n"
                            "zip 파일을 오른쪽 클릭 → [모두 압축 풀기]로 푼 다음,\n"
                            "풀린 폴더의 CartChecker.exe를 실행해 주세요.")
        return
    lnk = report.desktop() / "장바구니 대조.lnk"
    if lnk.exists() or w.settings.value("shortcut_asked", False, bool):
        return
    w.settings.setValue("shortcut_asked", True)
    if QMessageBox.question(w, APP_NAME, "바탕화면에 '장바구니 대조' 바로가기를 만들까요?\n"
                            "(다음부터 바탕화면 아이콘으로 실행할 수 있어요)") != QMessageBox.Yes:
        return
    if not make_shortcut(lnk, exe):
        QMessageBox.information(w, APP_NAME, "바로가기를 만들지 못했어요.\n"
                                "CartChecker.exe 오른쪽 클릭 → 보내기 → 바탕 화면에 바로 가기 만들기 를 해 주세요.")


def make_shortcut(lnk: Path, exe: Path) -> bool:
    import base64, subprocess
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:CC_LNK);"
          "$s.TargetPath=$env:CC_EXE;$s.WorkingDirectory=$env:CC_DIR;$s.IconLocation=$env:CC_EXE+',0';"
          "$s.Description='장바구니 대조';$s.Save()")
    env = dict(os.environ, CC_LNK=str(lnk), CC_EXE=str(exe), CC_DIR=str(exe.parent))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand",
                            base64.b64encode(ps.encode("utf-16-le")).decode()],
                           env=env, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0 and lnk.exists()
    except Exception as e:  # noqa
        report.log_exception("바로가기 만들기", e)
        return False


def main():
    try:
        _main()
    except SystemExit:
        raise
    except BaseException as e:  # noqa
        report.startup_failure(VERSION, e)
        sys.exit(1)


def _main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CartChecker.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    report.trail(f"시작 v{VERSION}")
    w = Main(); w.show()
    install_error_hooks()
    QTimer.singleShot(400, lambda: first_run_checks(w))
    QTimer.singleShot(3000, w.check_update)          # 새 버전 확인(인터넷이 없으면 조용히 넘어감)
    if "--updated" in sys.argv:
        QTimer.singleShot(600, lambda: w.status(f"v{VERSION}(으)로 업데이트했어요."))
    xs = [a for a in sys.argv[1:] if a.lower().endswith((".xls", ".xlsx"))]
    if xs:
        w.load_excels(xs)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
