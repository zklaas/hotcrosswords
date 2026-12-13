#!/usr/bin/env python3
"""Hot Cross Words — a crossword puzzle creator.

Select squares in a row or column to make a word or to black them out, give each
word a clue (your own, or one Claude suggests through Hot Cross Words' own
claude-hot-cross-words-docker), let the English dictionary suggest words that
fit or that build off the words already placed, and save the puzzle as JSON or
as a PDF to solve (or with the answers).

    hot-cross-words [FILE.json]
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen,
                         QUndoCommand, QUndoStack)
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                             QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QSizePolicy,
                             QSpinBox, QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import hcw_claude  # noqa: E402
import hcw_dict  # noqa: E402
import hcw_pdf  # noqa: E402
from hcw_paths import CONFIG_DIR, DOCS_DIR, MONO, WINDOWS, font  # noqa: E402
from hcw_model import ACROSS, DOWN, MAX_SIZE, Entry, Puzzle, line_cells, other, step  # noqa: E402

APP = "Hot Cross Words"
NO_WORDS = "\x00no-words"      # the dictionary pane's "how to get word lists" row
CONFIG = CONFIG_DIR
DOCS = DOCS_DIR
ICON = HERE / "icons" / "hot-cross-words.png"

DEFAULTS = {"source": hcw_dict.DEFAULT_SOURCE, "proper": False, "extra_file": "", "recent": [],
            "model": "", "difficulty": "Medium", "symmetric": False, "page": "letter",
            "enumeration": True, "unused": "hide", "freeform": True, "min_len": 3, "max_len": 9,
            "width": 15, "height": 15}

C_BLOCK = QColor("#222222")
C_UNUSED = QColor("#ececec")
C_SEL = QColor("#ffe08a")
C_WORD = QColor("#d6e9f8")
C_CURSOR = QColor("#f4a259")
C_PREVIEW = QColor("#1f6feb")
C_NUM = QColor("#444444")


# ---------------------------------------------------------------- settings
class Settings(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        try:
            self.update(json.loads((CONFIG / "settings.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            CONFIG.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG / "settings.json.tmp"
            tmp.write_text(json.dumps(self, indent=2), encoding="utf-8")
            tmp.replace(CONFIG / "settings.json")
        except OSError:
            pass


class Snapshot(QUndoCommand):
    """One change: the whole puzzle before and after (puzzles are small)."""

    def __init__(self, win, label, before, after, view_before, view_after):
        super().__init__(label)
        self.win, self.before, self.after = win, before, after
        self.vb, self.va = view_before, view_after
        self.first = True

    def redo(self):
        if self.first:
            self.first = False
            return
        self.win.restore(self.after, self.va)

    def undo(self):
        self.win.restore(self.before, self.vb)


# ---------------------------------------------------------------- the grid
class GridView(QWidget):
    selectionChanged = pyqtSignal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.cursor = (0, 0)
        self.direction = ACROSS
        self.sel: list[tuple[int, int]] = [(0, 0)]
        self.sel_dir = ACROSS
        self.anchor = None
        self.dragging = False
        self.press_cell = None
        self.preview = None                  # (cells, word)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(300, 300)

    @property
    def puz(self):
        return self.win.puz

    # ------------------------------------------------------------ geometry
    def metrics(self):
        m = 12
        cs = min((self.width() - 2 * m) / self.puz.width, (self.height() - 2 * m) / self.puz.height)
        cs = max(10.0, min(cs, 64.0))
        x0 = (self.width() - cs * self.puz.width) / 2
        y0 = (self.height() - cs * self.puz.height) / 2
        return cs, x0, y0

    def cell_at(self, pos):
        cs, x0, y0 = self.metrics()
        c = int((pos.x() - x0) // cs)
        r = int((pos.y() - y0) // cs)
        if self.puz.inside(r, c):
            return r, c
        return None

    def sizeHint(self):
        return QSize(640, 640)

    # ------------------------------------------------------------ selection
    def set_selection(self, cells, direction, cursor=None):
        self.sel = list(cells) or [self.cursor]
        self.sel_dir = direction
        if cursor is not None:
            self.cursor = cursor
        if len(self.sel) > 1:
            self.direction = direction
        self.preview = None
        self.update()
        self.selectionChanged.emit()

    def select_at_cursor(self):
        """The word through the cursor in the current direction, else the other, else the square."""
        r, c = self.cursor
        for d in (self.direction, other(self.direction)):
            e = self.puz.entry_at(r, c, d)
            if e:
                self.direction = d
                self.set_selection(e.cells(), d)
                return
        self.set_selection([self.cursor], self.direction)

    def select_entry(self, e):
        self.cursor = (e.row, e.col)
        self.direction = e.direction
        self.set_selection(e.cells(), e.direction)

    def _line(self, a, b):
        cells, d = line_cells(a, b)
        if cells is None:                    # off the line: follow the longer axis
            if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
                cells, d = line_cells(a, (b[0], a[1]))
            else:
                cells, d = line_cells(a, (a[0], b[1]))
        if len(cells) == 1:
            d = self.direction
        return cells, d

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, ev):
        cell = self.cell_at(ev.position())
        if cell is None:
            return
        self.setFocus()
        if ev.button() == Qt.MouseButton.RightButton:
            if cell not in self.sel:
                self.cursor = cell
                self.select_at_cursor()
            self.win.grid_menu(ev.globalPosition().toPoint())
            return
        if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            a = self.anchor or self.cursor
            cells, d = self._line(a, cell)
            self.anchor = a
            self.set_selection(cells, d, cursor=cell)
            return
        self.anchor = cell
        self.press_cell = cell
        self.dragging = False

    def mouseMoveEvent(self, ev):
        if self.press_cell is None:
            return
        cell = self.cell_at(ev.position())
        if cell is None or (cell == self.press_cell and not self.dragging):
            return
        self.dragging = True
        cells, d = self._line(self.press_cell, cell)
        self.set_selection(cells, d, cursor=self.press_cell)

    def mouseReleaseEvent(self, ev):
        cell, self.press_cell = self.press_cell, None
        if cell is None or self.dragging:
            self.dragging = False
            return
        if cell == self.cursor and len(self.sel) >= 1 and cell in self.sel:
            self.direction = other(self.direction)
        self.cursor = cell
        self.select_at_cursor()

    def mouseDoubleClickEvent(self, ev):
        self.win.focus_answer()

    # ------------------------------------------------------------ keys
    def move(self, dr, dc, extend=False):
        r, c = self.cursor
        nr, nc = r + dr, c + dc
        if not self.puz.inside(nr, nc):
            return
        if extend:
            a = self.anchor or self.cursor
            self.anchor = a
            cells, d = self._line(a, (nr, nc))
            self.set_selection(cells, d, cursor=(nr, nc))
            return
        self.cursor = (nr, nc)
        self.anchor = (nr, nc)
        self.direction = ACROSS if dc else DOWN
        if (nr, nc) in self.sel and len(self.sel) > 1 and self.sel_dir == self.direction:
            self.update()
            self.selectionChanged.emit()
        else:
            self.select_at_cursor()

    def advance(self, back=False):
        dr, dc = step(self.direction)
        if back:
            dr, dc = -dr, -dc
        r, c = self.cursor
        nr, nc = r + dr, c + dc
        if self.puz.inside(nr, nc) and not self.puz.is_block(nr, nc):
            self.cursor = (nr, nc)
            if (nr, nc) not in self.sel:
                self.select_at_cursor()
                return
        self.update()
        self.selectionChanged.emit()

    def keyPressEvent(self, ev):
        k, mods, text = ev.key(), ev.modifiers(), ev.text()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return super().keyPressEvent(ev)
        arrows = {Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0)}
        if k in arrows:
            self.move(*arrows[k], extend=shift)
        elif text and text.isascii() and text.isalpha():
            r, c = self.cursor
            if self.puz.is_block(r, c):
                return
            self.win.change("Type a letter", lambda: self.puz.set_letter(r, c, text.upper()))
            self.advance()
        elif k == Qt.Key.Key_Backspace:
            r, c = self.cursor
            if not self.puz.letter(r, c):
                self.advance(back=True)
                r, c = self.cursor
            if self.puz.letter(r, c):
                self.win.change("Clear a letter", lambda: self.puz.set_letter(r, c, ""))
        elif k == Qt.Key.Key_Delete:
            self.win.clear_letters()
        elif k == Qt.Key.Key_Space:
            self.direction = other(self.direction)
            self.select_at_cursor()
        elif text in (".", "#"):
            self.win.toggle_block_at(self.cursor)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.win.focus_answer()
        elif k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.win.next_entry(back=(k == Qt.Key.Key_Backtab or shift))
        elif k == Qt.Key.Key_Escape:
            self.select_at_cursor()
        else:
            super().keyPressEvent(ev)

    def focusNextPrevChild(self, nxt):
        return False                         # Tab moves between words, not widgets

    # ------------------------------------------------------------ paint
    def paintEvent(self, ev):
        puz = self.puz
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.fillRect(self.rect(), self.palette().window())
        cs, x0, y0 = self.metrics()
        used = puz.used_cells()
        nums = puz.numbering()
        sel = set(self.sel)
        word = set()
        e = puz.find(self.sel, self.sel_dir)
        if e is None:
            e2 = puz.entry_at(*self.cursor, self.direction)
            word = set(e2.cells()) if e2 else set()
        prev = dict(zip(self.preview[0], self.preview[1])) if self.preview else {}
        fnum = QFont(self.font())
        fnum.setPixelSize(max(7, int(cs * 0.27)))
        flet = QFont(self.font())
        flet.setPixelSize(max(9, int(cs * 0.56)))
        flet.setBold(True)
        grid_pen = QPen(QColor("#888888"), 1)
        for r in range(puz.height):
            for c in range(puz.width):
                rect = QRectF(x0 + c * cs, y0 + r * cs, cs, cs)
                if puz.is_block(r, c):
                    p.fillRect(rect, C_BLOCK)
                    if (r, c) in sel:
                        p.fillRect(rect.adjusted(cs * .3, cs * .3, -cs * .3, -cs * .3), C_SEL)
                    continue
                bg = QColor("white") if (r, c) in used else C_UNUSED
                if (r, c) in word:
                    bg = C_WORD
                if (r, c) in sel and len(self.sel) > 1:
                    bg = C_SEL
                if (r, c) == self.cursor:
                    bg = C_CURSOR
                p.fillRect(rect, bg)
                p.setPen(grid_pen)
                p.drawRect(rect)
                n = nums.get((r, c))
                if n:
                    p.setFont(fnum)
                    p.setPen(C_NUM)
                    p.drawText(rect.adjusted(cs * .06, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, str(n))
                ch = puz.letter(r, c)
                pv = prev.get((r, c))
                if pv and not ch:
                    p.setFont(flet)
                    p.setPen(C_PREVIEW)
                    p.drawText(rect.adjusted(0, cs * .12, 0, 0), Qt.AlignmentFlag.AlignCenter, pv)
                elif ch:
                    p.setFont(flet)
                    p.setPen(QColor("#c62828") if pv and pv != ch else QColor("black"))
                    p.drawText(rect.adjusted(0, cs * .12, 0, 0), Qt.AlignmentFlag.AlignCenter, ch)
        if prev:
            cells = self.preview[0]
            (r0, c0), (r1, c1) = cells[0], cells[-1]
            p.setPen(QPen(C_PREVIEW, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x0 + c0 * cs, y0 + r0 * cs, (c1 - c0 + 1) * cs, (r1 - r0 + 1) * cs))
        p.setPen(QPen(QColor("#222222"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(x0, y0, cs * puz.width, cs * puz.height))
        p.end()


# ---------------------------------------------------------------- dialogs
class SizeDialog(QDialog):
    def __init__(self, parent, title, w, h, note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QFormLayout(self)
        self.w = QSpinBox()
        self.w.setRange(2, MAX_SIZE)
        self.w.setValue(w)
        self.h = QSpinBox()
        self.h.setRange(2, MAX_SIZE)
        self.h.setValue(h)
        lay.addRow("Squares across:", self.w)
        lay.addRow("Squares down:", self.h)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            n.setStyleSheet("color:#666")
            lay.addRow(n)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)


class PdfDialog(QDialog):
    def __init__(self, parent, settings, what):
        super().__init__(parent)
        self.setWindowTitle("Save as PDF")
        lay = QVBoxLayout(self)
        box = QGroupBox("What to save")
        bl = QVBoxLayout(box)
        self.radios = {}
        for key, text in ((hcw_pdf.PUZZLE, "The puzzle, to solve (no answers)"),
                          (hcw_pdf.SOLUTION, "The solution (grid filled in, answers after the clues)"),
                          (hcw_pdf.BOTH, "Both: the puzzle, then the solution on its own page")):
            rb = QRadioButton(text)
            rb.setChecked(key == what)
            self.radios[key] = rb
            bl.addWidget(rb)
        lay.addWidget(box)
        form = QFormLayout()
        self.page = QComboBox()
        for k, (label, _id) in hcw_pdf.PAGES.items():
            self.page.addItem(label, k)
        self.page.setCurrentIndex(max(0, self.page.findData(settings["page"])))
        form.addRow("Paper:", self.page)
        lay.addLayout(form)
        self.enum = QCheckBox("Show each answer's length after its clue, e.g. (5)")
        self.enum.setChecked(settings["enumeration"])
        self.unused = QComboBox()
        for k, label in hcw_pdf.UNUSED.items():
            self.unused.addItem(label, k)
        self.unused.setCurrentIndex(max(0, self.unused.findData(settings["unused"])))
        form.addRow("Squares in no word:", self.unused)
        lay.addWidget(self.enum)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def what(self):
        return next(k for k, rb in self.radios.items() if rb.isChecked())


class Bridge(QObject):
    text = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


# ---------------------------------------------------------------- the window
class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.settings = Settings()
        self.puz = Puzzle(self.settings["width"], self.settings["height"])
        self.path: Path | None = None
        self.index = None
        self.client = None
        self.busy = False
        self.cancel_flag = False
        self.undo = QUndoStack(self)
        self.undo.cleanChanged.connect(lambda _c: self.update_title())
        self.setWindowIcon(QIcon(str(ICON)))
        self.resize(1320, 860)

        self.grid = GridView(self)
        self.grid.selectionChanged.connect(self.on_selection)
        self._build_header()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 6, 6)
        ll.addLayout(self.header)
        ll.addWidget(self.grid, 1)
        self.legend = QLabel("Drag across squares (or Shift+click) to select a row or column of squares.  "
                             "Type letters straight into the grid; Space turns the direction; "
                             ". blacks out a square; Tab goes to the next word.")
        self.legend.setWordWrap(True)
        self.legend.setStyleSheet("color:#666")
        ll.addWidget(self.legend)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_word_tab(), "Word")
        self.tabs.addTab(self._build_build_tab(), "Build on")
        self.tabs.addTab(self._build_clues_tab(), "Clues")
        self.tabs.currentChanged.connect(lambda _i: self.refresh_tab())
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([760, 540])
        self.setCentralWidget(split)
        self._build_menus()
        self.dict_timer = QTimer(self, singleShot=True, interval=120, timeout=self.refresh_dictionary)
        self.build_timer = QTimer(self, singleShot=True, interval=200, timeout=self.refresh_build)
        self.load_dictionary()
        if path:
            self.open_path(Path(path))
        self.reset_view()
        self.update_title()
        self.update_signin()

    # ------------------------------------------------------------ building the window
    def _build_header(self):
        self.header = QHBoxLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Title")
        self.author_edit = QLineEdit()
        self.author_edit.setPlaceholderText("Author")
        self.theme_edit = QLineEdit()
        self.theme_edit.setPlaceholderText("Theme (Claude uses it for suggestions)")
        for lab, w, attr, stretch in (("Title", self.title_edit, "title", 3), ("Author", self.author_edit, "author", 2),
                                      ("Theme", self.theme_edit, "theme", 3)):
            self.header.addWidget(QLabel(lab + ":"))
            self.header.addWidget(w, stretch)
            w.editingFinished.connect(lambda w=w, attr=attr: self._set_detail(attr, w.text()))

    def _set_detail(self, attr, value):
        if getattr(self.puz, attr) != value:
            self.change(f"Change the {attr}", lambda: setattr(self.puz, attr, value))

    def _build_word_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.sel_label = QLabel()
        self.sel_label.setWordWrap(True)
        self.sel_label.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.sel_label)
        form = QFormLayout()
        self.answer_edit = QLineEdit()
        self.answer_edit.setPlaceholderText("Letters A-Z; ? leaves a square empty")
        self.answer_edit.setFont(font(MONO, 13, True))
        self.answer_edit.textEdited.connect(self._answer_typed)
        self.answer_edit.returnPressed.connect(self.save_word)
        self.clue_edit = QPlainTextEdit()
        self.clue_edit.setPlaceholderText("The clue for this word")
        self.clue_edit.setMaximumHeight(70)
        form.addRow("Answer:", self.answer_edit)
        form.addRow("Clue:", self.clue_edit)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.save_btn = QPushButton("Add word")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self.save_word)
        self.remove_btn = QPushButton("Remove word")
        self.remove_btn.clicked.connect(self.remove_word)
        self.block_btn = QPushButton("Black out squares")
        self.block_btn.clicked.connect(lambda: self.set_blocks(True))
        self.open_btn = QPushButton("Open squares")
        self.open_btn.clicked.connect(lambda: self.set_blocks(False))
        for b in (self.save_btn, self.remove_btn, self.block_btn, self.open_btn):
            row.addWidget(b)
        lay.addLayout(row)
        self.word_msg = QLabel()
        self.word_msg.setWordWrap(True)
        self.word_msg.setStyleSheet("color:#b26a00")
        lay.addWidget(self.word_msg)

        g = QGroupBox("Dictionary words that fit")
        gl = QVBoxLayout(g)
        frow = QHBoxLayout()
        self.dict_filter = QLineEdit()
        self.dict_filter.setPlaceholderText("Only words containing…")
        self.dict_filter.textChanged.connect(lambda _t: self.dict_timer.start())
        self.dict_count = QLabel()
        frow.addWidget(self.dict_filter, 1)
        frow.addWidget(self.dict_count)
        gl.addLayout(frow)
        self.dict_list = QListWidget()
        self.dict_list.currentItemChanged.connect(self._preview_dict)
        self.dict_list.itemDoubleClicked.connect(self._use_dict)
        self.dict_list.setToolTip("Click to preview in the grid; double-click to use the word.  Words that "
                                  "leave every crossing word fillable come first.")
        gl.addWidget(self.dict_list, 1)
        lay.addWidget(g, 3)

        g2 = QGroupBox("Ask Claude")
        gl2 = QVBoxLayout(g2)
        crow = QHBoxLayout()
        self.diff_combo = QComboBox()
        self.diff_combo.addItems(hcw_claude.DIFFICULTIES)
        self.diff_combo.setCurrentText(self.settings["difficulty"])
        self.diff_combo.currentTextChanged.connect(lambda t: (self.settings.__setitem__("difficulty", t), self.settings.save()))
        self.ask_words_btn = QPushButton("Suggest words + clues")
        self.ask_words_btn.setToolTip("Claude suggests answers that fit the selected squares, each with a clue.")
        self.ask_words_btn.clicked.connect(self.ask_words)
        self.ask_clues_btn = QPushButton("Suggest clues")
        self.ask_clues_btn.setToolTip("Claude suggests clues for the answer above.")
        self.ask_clues_btn.clicked.connect(self.ask_clues)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self.stop_claude)
        self.stop_btn.setEnabled(False)
        crow.addWidget(QLabel("Clues:"))
        crow.addWidget(self.diff_combo)
        crow.addWidget(self.ask_words_btn)
        crow.addWidget(self.ask_clues_btn)
        crow.addWidget(self.stop_btn)
        crow.addStretch(1)
        gl2.addLayout(crow)
        self.claude_list = QListWidget()
        self.claude_list.setWordWrap(True)
        self.claude_list.itemClicked.connect(self._use_claude)
        self.claude_list.setToolTip("Click a suggestion to put it in the Answer and Clue boxes, then Add word.")
        gl2.addWidget(self.claude_list, 1)
        self.claude_status = QLabel()
        self.claude_status.setWordWrap(True)
        self.claude_status.setStyleSheet("color:#666")
        gl2.addWidget(self.claude_status)
        lay.addWidget(g2, 2)
        return w

    def _build_build_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        intro = QLabel("Dictionary words that cross the words already in the puzzle and fit the grid.  "
                       "Click one to see it in the grid; double-click (or Place) to add it, then write its clue.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.only_sel = QCheckBox("Only words crossing the selected word")
        self.only_sel.setChecked(True)
        self.only_sel.toggled.connect(lambda _b: self.build_timer.start())
        row.addWidget(self.only_sel)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.min_len = QSpinBox()
        self.min_len.setRange(2, MAX_SIZE)
        self.min_len.setValue(self.settings["min_len"])
        self.max_len = QSpinBox()
        self.max_len.setRange(2, MAX_SIZE)
        self.max_len.setValue(self.settings["max_len"])
        for s in (self.min_len, self.max_len):
            s.valueChanged.connect(self._build_opts)
        self.freeform = QCheckBox("Keep new letters from touching other words side by side")
        self.freeform.setToolTip("On: criss-cross style, no accidental two-letter words.  Off: only black "
                                 "squares and the edge of the grid limit where a word can go.")
        self.freeform.setChecked(self.settings["freeform"])
        self.freeform.toggled.connect(self._build_opts)
        row.addWidget(QLabel("Length from"))
        row.addWidget(self.min_len)
        row.addWidget(QLabel("to"))
        row.addWidget(self.max_len)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self.freeform)
        self.build_label = QLabel()
        self.build_label.linkActivated.connect(lambda _l: self.show_no_words())
        self.build_label.setWordWrap(True)
        lay.addWidget(self.build_label)
        self.build_filter = QLineEdit()
        self.build_filter.setPlaceholderText("Only words containing…")
        self.build_filter.textChanged.connect(lambda _t: self.build_timer.start())
        lay.addWidget(self.build_filter)
        self.build_list = QListWidget()
        self.build_list.currentItemChanged.connect(self._preview_build)
        self.build_list.itemDoubleClicked.connect(lambda _i: self.place_build())
        lay.addWidget(self.build_list, 1)
        row = QHBoxLayout()
        b = QPushButton("Place word")
        b.clicked.connect(self.place_build)
        row.addStretch(1)
        row.addWidget(b)
        lay.addLayout(row)
        return w

    def _build_opts(self, *_a):
        self.settings.update(min_len=self.min_len.value(), max_len=self.max_len.value(),
                             freeform=self.freeform.isChecked())
        self.settings.save()
        self.build_timer.start()

    def _build_clues_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.across_list = QListWidget()
        self.down_list = QListWidget()
        for lab, lst in (("Across", self.across_list), ("Down", self.down_list)):
            l = QLabel(f"<b>{lab}</b>")
            lay.addWidget(l)
            lst.setWordWrap(True)
            lst.itemClicked.connect(self._pick_clue)
            lst.itemDoubleClicked.connect(lambda it: (self._pick_clue(it), self.tabs.setCurrentIndex(0),
                                                       self.clue_edit.setFocus()))
            lay.addWidget(lst, 3)
        lay.addWidget(QLabel("<b>Still to do</b>"))
        self.problem_list = QListWidget()
        self.problem_list.setWordWrap(True)
        self.problem_list.itemClicked.connect(self._pick_clue)
        lay.addWidget(self.problem_list, 2)
        return w

    def _build_menus(self):
        mb = self.menuBar()

        def act(menu, text, fn, key=None, tip=""):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            if tip:
                a.setStatusTip(tip)
            a.triggered.connect(lambda _c=False: fn())
            menu.addAction(a)
            return a

        f = mb.addMenu("&File")
        self.a_new = act(f, "&New puzzle…", self.new_puzzle, QKeySequence.StandardKey.New)
        self.a_open = act(f, "&Open…", self.open_dialog, QKeySequence.StandardKey.Open)
        self.recent_menu = f.addMenu("Open &recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        f.addSeparator()
        self.a_save = act(f, "&Save", self.save, QKeySequence.StandardKey.Save)
        act(f, "Save &as…", self.save_as, QKeySequence.StandardKey.SaveAs)
        f.addSeparator()
        self.a_pdf = act(f, "Save puzzle as &PDF…", lambda: self.export_pdf(hcw_pdf.PUZZLE), "Ctrl+P")
        act(f, "Save s&olution as PDF…", lambda: self.export_pdf(hcw_pdf.SOLUTION), "Ctrl+Shift+P")
        f.addSeparator()
        act(f, "&Quit", self.close, QKeySequence.StandardKey.Quit)

        e = mb.addMenu("&Edit")
        self.a_undo = act(QMenu(), "&Undo", self.undo.undo, QKeySequence.StandardKey.Undo)
        self.a_redo = act(QMenu(), "&Redo", self.undo.redo, QKeySequence.StandardKey.Redo)
        self.a_undo.setEnabled(False)
        self.a_redo.setEnabled(False)
        self.undo.canUndoChanged.connect(self.a_undo.setEnabled)
        self.undo.canRedoChanged.connect(self.a_redo.setEnabled)
        self.undo.undoTextChanged.connect(lambda t: self.a_undo.setStatusTip(f"Undo: {t}" if t else ""))
        self.undo.redoTextChanged.connect(lambda t: self.a_redo.setStatusTip(f"Redo: {t}" if t else ""))
        e.addAction(self.a_undo)
        e.addAction(self.a_redo)
        e.addSeparator()
        act(e, "Make a &word of the selected squares", self.focus_answer, "Ctrl+W")
        act(e, "&Black out the selected squares", lambda: self.set_blocks(True), "Ctrl+B")
        act(e, "&Open the selected squares", lambda: self.set_blocks(False), "Ctrl+Shift+B")
        act(e, "&Clear letters in the selected squares", self.clear_letters)
        act(e, "&Remove the selected word", self.remove_word)

        p = mb.addMenu("&Puzzle")
        act(p, "&Grid size…", self.resize_grid)
        self.a_sym = QAction("&Symmetric black squares", self, checkable=True)
        self.a_sym.setChecked(self.settings["symmetric"])
        self.a_sym.setStatusTip("Blacking out a square also blacks out its mirror square (rotational symmetry, "
                                "as in American-style crosswords).")
        self.a_sym.toggled.connect(lambda b: (self.settings.__setitem__("symmetric", b), self.settings.save()))
        p.addAction(self.a_sym)
        act(p, "Make &words of every open run of squares", self.words_for_runs,
            tip="For a grid laid out with black squares: every run of 2+ open squares becomes a word to fill.")
        act(p, "&Check the puzzle", lambda: self.tabs.setCurrentIndex(2))

        d = mb.addMenu("&Dictionary")
        self.a_nowords = act(d, "No word lists: how to get them…", self.show_no_words)
        self.a_nowords.setVisible(False)
        self.src_group = QActionGroup(self)
        self.src_actions = {}
        for key, (label, _names) in hcw_dict.SOURCES.items():
            a = QAction(label, self, checkable=True)
            a.setChecked(key == self.settings["source"])
            self.src_actions[key] = a
            a.triggered.connect(lambda _c=False, key=key: self._set_source(key))
            self.src_group.addAction(a)
            d.addAction(a)
        d.addSeparator()
        self.a_proper = QAction("Include &names (words with capitals)", self, checkable=True)
        self.a_proper.setChecked(self.settings["proper"])
        self.a_proper.toggled.connect(lambda b: (self.settings.__setitem__("proper", b), self.load_dictionary()))
        d.addAction(self.a_proper)
        act(d, "&Add a word list file…", self.add_word_list)
        act(d, "&Where to get word lists…", self.show_no_words)
        self.a_noextra = act(d, "&Stop using the added word list", lambda: (self.settings.__setitem__("extra_file", ""),
                                                                               self.load_dictionary()))

        c = mb.addMenu("&Claude")
        act(c, "&Sign in…", self.sign_in)
        mm = c.addMenu("&Model")
        self.model_group = QActionGroup(self)
        for key, label in hcw_claude.MODELS:
            a = QAction(label, self, checkable=True)
            a.setChecked(key == self.settings["model"])
            a.triggered.connect(lambda _c=False, key=key: self._set_model(key))
            self.model_group.addAction(a)
            mm.addAction(a)

        h = mb.addMenu("&Help")
        act(h, "&How to make a puzzle", self.show_help, QKeySequence.StandardKey.HelpContents)
        act(h, "&About Hot Cross Words", self.show_about)

        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(tb)
        for a in (self.a_new, self.a_open, self.a_save):
            tb.addAction(a)
        tb.addSeparator()
        tb.addAction(self.a_undo)
        tb.addAction(self.a_redo)
        tb.addSeparator()
        b = QAction("Grid size…", self)
        b.triggered.connect(self.resize_grid)
        tb.addAction(b)
        tb.addAction(self.a_sym)
        tb.addSeparator()
        b = QAction("PDF (puzzle)…", self)
        b.triggered.connect(lambda: self.export_pdf(hcw_pdf.PUZZLE))
        tb.addAction(b)
        b = QAction("PDF (solution)…", self)
        b.triggered.connect(lambda: self.export_pdf(hcw_pdf.SOLUTION))
        tb.addAction(b)
        tb.addSeparator()
        b = QAction("Sign in to Claude…", self)
        b.triggered.connect(self.sign_in)
        tb.addAction(b)
        self.signin_label = QLabel()
        self.statusBar().addPermanentWidget(self.signin_label)

    # ------------------------------------------------------------ changes and undo
    def view_state(self):
        return {"cursor": self.grid.cursor, "sel": list(self.grid.sel), "dir": self.grid.sel_dir,
                "direction": self.grid.direction}

    def change(self, label, fn):
        before = self.puz.to_dict()
        vb = self.view_state()
        result = fn()
        after = self.puz.to_dict()
        if before != after:
            self.undo.push(Snapshot(self, label, before, after, vb, self.view_state()))
            self.refresh_all()
        return result

    def restore(self, state, view):
        self.puz = Puzzle.from_dict(state)
        g = self.grid
        g.cursor = tuple(view["cursor"]) if self.puz.inside(*view["cursor"]) else (0, 0)
        g.direction = view["direction"]
        cells = [tuple(c) for c in view["sel"] if self.puz.inside(*c)]
        g.set_selection(cells or [g.cursor], view["dir"])
        self.refresh_all()

    def refresh_all(self):
        for w, v in ((self.title_edit, self.puz.title), (self.author_edit, self.puz.author),
                     (self.theme_edit, self.puz.theme)):
            if w.text() != v:
                w.setText(v)
        self.grid.update()
        self.on_selection(keep_fields=True, grid_changed=True)
        self.refresh_tab()

    def reset_view(self):
        self.grid.cursor = (0, 0)
        self.grid.direction = ACROSS
        self.grid.anchor = None
        self.grid.set_selection([(0, 0)], ACROSS)
        self.refresh_all()

    def update_title(self):
        name = self.path.name if self.path else "Untitled"
        mark = "" if self.undo.isClean() else " •"
        self.setWindowTitle(f"{name}{mark} — {APP}")

    # ------------------------------------------------------------ selection
    def current_entry(self):
        return self.puz.find(self.grid.sel, self.grid.sel_dir)

    def on_selection(self, keep_fields=False, grid_changed=False):
        g, puz = self.grid, self.puz
        cells, d = g.sel, g.sel_dir
        e = self.current_entry()
        n = len(cells)
        r, c = cells[0]
        blocks = sum(puz.is_block(*rc) for rc in cells)
        pat = puz.pattern(cells)
        if e:
            num = puz.number(e)
            head = f"<b>{num} {d}</b> · {n} letters · <span style='font-family:monospace'>{pat}</span>"
        elif n == 1:
            head = (f"Square at row {r + 1}, column {c + 1}"
                    + (" (black)" if blocks else "") + ".  Drag along a row or column to select more.")
        else:
            head = (f"<b>{n} squares {d}</b> from row {r + 1}, column {c + 1} · "
                    f"<span style='font-family:monospace'>{pat}</span>"
                    + (f" · <span style='color:#c62828'>{blocks} black</span>" if blocks else ""))
        self.sel_label.setText(head)
        self.save_btn.setText("Save word" if e else "Add word")
        self.save_btn.setEnabled(n >= 2 and not blocks)
        self.remove_btn.setEnabled(e is not None)
        self.ask_words_btn.setEnabled(n >= 2 and not blocks and not self.busy)
        self.ask_clues_btn.setEnabled(n >= 2 and not blocks and not self.busy)
        sel_key = (tuple(cells), d)
        if not keep_fields or getattr(self, "_shown_sel", None) != sel_key:
            self._shown_sel = sel_key
            self.answer_edit.setMaxLength(max(n, 1))
            self.answer_edit.setText(pat if n >= 2 and not blocks and pat.strip("?") else "")
            self.clue_edit.setPlainText(e.clue if e else "")
            self.word_msg.setText("")
            if not self.busy:
                self.claude_list.clear()
        elif grid_changed and not self.answer_edit.hasFocus() and n >= 2 and not blocks:
            want = pat if pat.strip("?") else ""
            if self.answer_edit.text() != want:
                self.answer_edit.setText(want)
        self.dict_timer.start()
        if self.tabs.currentIndex() == 1:
            self.build_timer.start()

    def update_buttons(self):
        cells = self.grid.sel
        ok = len(cells) >= 2 and not any(self.puz.is_block(*rc) for rc in cells)
        self.ask_words_btn.setEnabled(ok and not self.busy)
        self.ask_clues_btn.setEnabled(ok and not self.busy)

    def focus_answer(self):
        self.tabs.setCurrentIndex(0)
        self.answer_edit.setFocus()
        self.answer_edit.selectAll()

    def next_entry(self, back=False):
        order = self.puz.sorted_entries(ACROSS) + self.puz.sorted_entries(DOWN)
        if not order:
            return
        cur = self.current_entry()
        i = order.index(cur) if cur in order else -1
        i = (i + (-1 if back else 1)) % len(order)
        self.grid.select_entry(order[i])

    def grid_menu(self, pos):
        m = QMenu(self)
        n = len(self.grid.sel)
        e = self.current_entry()
        a = m.addAction("Edit word…" if e else "Make a word of these squares…", self.focus_answer)
        a.setEnabled(n >= 2)
        m.addAction("Black out", lambda: self.set_blocks(True))
        m.addAction("Open (remove black)", lambda: self.set_blocks(False))
        m.addAction("Clear letters", self.clear_letters)
        a = m.addAction("Remove word", self.remove_word)
        a.setEnabled(e is not None)
        m.addSeparator()
        a = m.addAction("Words that build off this word", lambda: (self.only_sel.setChecked(True),
                                                                   self.tabs.setCurrentIndex(1)))
        a.setEnabled(e is not None)
        m.exec(pos)

    # ------------------------------------------------------------ word editing
    def _answer_typed(self, text):
        clean = re.sub(r"[^A-Z?]", "", text.upper().replace(" ", "?").replace(".", "?"))
        if clean != text:
            pos = self.answer_edit.cursorPosition()
            self.answer_edit.setText(clean)
            self.answer_edit.setCursorPosition(min(pos, len(clean)))
        n = len(self.grid.sel)
        self.word_msg.setText("" if len(clean) in (0, n) else f"The answer needs {n} letters (now {len(clean)}).")
        if len(clean) == n:
            self.grid.preview = (self.grid.sel, clean)
            self.grid.update()

    def save_word(self):
        g, puz = self.grid, self.puz
        cells, d = g.sel, g.sel_dir
        if len(cells) < 2:
            self.word_msg.setText("Select at least two squares in a row or column first.")
            return
        if any(puz.is_block(*rc) for rc in cells):
            self.word_msg.setText("Open the black squares first (Open squares), or select other squares.")
            return
        ans = self.answer_edit.text().upper()
        if not ans:
            ans = "?" * len(cells)
        if len(ans) != len(cells):
            self.word_msg.setText(f"The answer needs {len(cells)} letters; it has {len(ans)}.")
            return
        r, c = cells[0]
        e = Entry(r, c, d, len(cells))
        clashes = puz.conflicts(e, ans)
        if clashes:
            nums = []
            for (rc, old, new) in clashes:
                for x in puz.entries_at(*rc):
                    if x.direction != d:
                        nums.append(f"{puz.number(x)} {x.direction} ({old}→{new})")
            msg = (f"This answer changes {len(clashes)} letter(s) already in the grid"
                   + (": " + ", ".join(nums) if nums else "") + ".  Change them?")
            if QMessageBox.question(self, APP, msg) != QMessageBox.StandardButton.Yes:
                return
        clue = self.clue_edit.toPlainText().strip()
        word = ans.replace("?", "")
        if word and len(word) == len(cells) and self.index and len(self.index) and word not in self.index:
            self.statusBar().showMessage(f"{word} is not in the dictionary (added anyway).", 6000)
        replaced = self.change("Add word" if not self.current_entry() else "Save word",
                               lambda: puz_place(self.puz, e, ans, clue))
        if replaced:
            self.statusBar().showMessage(f"Replaced {len(replaced)} overlapping word(s) in the same direction.", 6000)
        self.grid.set_selection(cells, d)
        self.grid.setFocus()

    def remove_word(self):
        e = self.current_entry()
        if not e:
            return
        clear = QMessageBox.question(self, APP, "Also clear its letters (those no other word uses)?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
                                     QMessageBox.StandardButton.Cancel)
        if clear == QMessageBox.StandardButton.Cancel:
            return
        key = e.key()
        self.change("Remove word", lambda: self.puz.remove(
            next(x for x in self.puz.entries if x.key() == key and x.length == e.length),
            clear_letters=(clear == QMessageBox.StandardButton.Yes)))

    def set_blocks(self, on):
        cells = list(self.grid.sel)
        if on:
            hit = {x.key() for rc in cells for x in self.puz.entries_at(*rc)}
            if self.a_sym.isChecked():
                hit |= {x.key() for rc in cells for x in self.puz.entries_at(*self.puz.mirror(*rc))}
            if hit and QMessageBox.question(self, APP, f"Blacking out these squares removes {len(hit)} word(s) "
                                            "that run through them.  Go ahead?") != QMessageBox.StandardButton.Yes:
                return
        self.change("Black out" if on else "Open squares",
                    lambda: self.puz.set_block(cells, on, self.a_sym.isChecked()))

    def toggle_block_at(self, rc):
        on = not self.puz.is_block(*rc)
        hit = self.puz.entries_at(*rc)
        if on and hit and QMessageBox.question(self, APP, f"Blacking out this square removes {len(hit)} word(s).  "
                                               "Go ahead?") != QMessageBox.StandardButton.Yes:
            return
        self.change("Black out" if on else "Open a square", lambda: self.puz.set_block([rc], on, self.a_sym.isChecked()))
        if on:
            self.grid.advance()

    def clear_letters(self):
        cells = list(self.grid.sel)
        self.change("Clear letters", lambda: [self.puz.set_letter(r, c, "") for r, c in cells])

    def words_for_runs(self):
        n = self.change("Make words of open runs", self.puz.make_words_for_runs)
        self.statusBar().showMessage(f"Added {n or 0} word(s).", 6000)

    # ------------------------------------------------------------ dictionary
    def load_dictionary(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.index = hcw_dict.load(self.settings["source"], self.settings["extra_file"], self.settings["proper"])
        finally:
            QApplication.restoreOverrideCursor()
        self.settings.save()
        self.a_noextra.setEnabled(bool(self.settings["extra_file"]))
        for key, a in self.src_actions.items():
            found, absent = hcw_dict.source_paths(key)
            a.setStatusTip(", ".join(found + [f"{n}: not downloaded" for n in absent]))
        miss = getattr(self.index, "missing", [])
        absent = getattr(self.index, "absent", [])
        self.a_nowords.setVisible(not len(self.index))
        if not len(self.index):
            self.statusBar().showMessage("No word lists: Hot Cross Words makes puzzles without them.  "
                                         "Dictionary ▸ No word lists: how to get them…", 15000)
        else:
            msg = f"Dictionary: {len(self.index):,} words"
            if absent:
                msg += " — not downloaded: " + ", ".join(absent) + " (Dictionary ▸ Where to get word lists…)"
            if miss:
                msg += " — could not read: " + ", ".join(miss)
            self.statusBar().showMessage(msg, 8000)
        self.dict_timer.start()
        self.build_timer.start()

    def show_no_words(self):
        """Where to get the word lists; Hot Cross Words does not ship them."""
        import html
        links = {k: f"\x00{k}\x00" for k in ("page", "american", "british")}
        text = html.escape(hcw_dict.no_words_text(**links)).replace("\n", "<br>").replace(
            "words/", f"<code>{html.escape(str(hcw_dict.WORDS_DIR))}</code>")
        urls = {"page": hcw_dict.WORDS_PAGE, "american": hcw_dict.LISTS["american-english"][1],
                "british": hcw_dict.LISTS["british-english"][1]}
        for k, url in urls.items():
            shown = url if k == "page" else "download (plain text)"
            text = text.replace(f"\x00{k}\x00", f'<a href="{html.escape(url)}">{shown}</a>')
        found = [f"{label}: <code>{html.escape(p)}</code>" for n, (label, _u) in hcw_dict.LISTS.items()
                 if (p := hcw_dict.find_list(n))]
        box = QMessageBox(self)
        box.setWindowTitle("Word lists")
        box.setIcon(QMessageBox.Icon.Information)
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(f"<p>{text}</p><p>" + ("Found: " + "<br>".join(found) if found
                                            else "No word list has been found yet.") + "</p>")
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        folder = box.addButton("Open the words folder", QMessageBox.ButtonRole.ActionRole)
        again = box.addButton("Check again", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is folder:
            hcw_dict.WORDS_DIR.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(hcw_dict.WORDS_DIR)))
        elif box.clickedButton() is again:
            self.load_dictionary()

    def _set_source(self, key):
        self.settings["source"] = key
        self.load_dictionary()

    def add_word_list(self):
        fn, _ = QFileDialog.getOpenFileName(self, "A word list (one word a line)", str(Path.home()),
                                            "Text files (*.txt *.dic *.lst);;All files (*)")
        if fn:
            self.settings["extra_file"] = fn
            self.load_dictionary()

    def refresh_dictionary(self):
        lst = self.dict_list
        lst.clear()
        cells, d = self.grid.sel, self.grid.sel_dir
        if not self.index:
            self.dict_count.setText("")
            it = QListWidgetItem("No word lists loaded: double-click here to see how to get them "
                                 "(Dictionary ▸ Where to get word lists…).")
            it.setData(Qt.ItemDataRole.UserRole, NO_WORDS)
            lst.addItem(it)
            return
        if len(cells) < 2 or any(self.puz.is_block(*rc) for rc in cells):
            self.dict_count.setText("")
            it = QListWidgetItem("Select two or more open squares in a row or column.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            lst.addItem(it)
            return
        pat = self.puz.pattern(cells)
        if "?" not in pat:
            self.dict_count.setText("")
            it = QListWidgetItem(f"Every square is filled: {pat} "
                                 + ("is in the dictionary." if pat in self.index else "is not in the dictionary.")
                                 + "  Clear letters to see other words that fit.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            lst.addItem(it)
            return
        cands = self.index.match(pat)
        flt = self.dict_filter.text().strip().upper()
        if flt:
            cands = [w for w in cands if flt in w]
        ranked = hcw_dict.rank_for_slot(self.puz, self.index, cells, d, cands, limit=400)
        self.dict_count.setText(f"{len(cands):,} fit" + (" (best 400 shown)" if len(cands) > 400 else ""))
        for w, _score, note in ranked:
            it = QListWidgetItem(w + (f"   · {note}" if note else ""))
            it.setData(Qt.ItemDataRole.UserRole, w)
            if note == "blocks a crossing":
                it.setForeground(QColor("#999999"))
            lst.addItem(it)

    def _preview_dict(self, it, _prev=None):
        if it and it.data(Qt.ItemDataRole.UserRole):
            self.grid.preview = (self.grid.sel, it.data(Qt.ItemDataRole.UserRole))
        else:
            self.grid.preview = None
        self.grid.update()

    def _use_dict(self, it):
        w = it.data(Qt.ItemDataRole.UserRole)
        if w == NO_WORDS:
            self.show_no_words()
        elif w:
            self.answer_edit.setText(w)
            self.clue_edit.setFocus()

    # ------------------------------------------------------------ build on
    def refresh_tab(self):
        i = self.tabs.currentIndex()
        if i == 1:
            self.build_timer.start()
        elif i == 2:
            self.refresh_clues()

    def refresh_build(self):
        if self.tabs.currentIndex() != 1:
            return
        if not self.index:
            self.build_list.clear()
            self.build_items = []
            self.build_label.setText('No word lists loaded: <a href="words">how to get them…</a>')
            return
        puz = self.puz
        e = self.current_entry()
        lst = self.build_list
        lst.clear()
        self.build_items = []
        if not puz.entries:
            self.build_label.setText("Add a first word (Word tab), then words that cross it appear here.")
            return
        if self.only_sel.isChecked() and e is None:
            self.build_label.setText("Select a word in the grid, or untick “Only words crossing the selected word”.")
            return
        targets = [e] if self.only_sel.isChecked() else None
        lo, hi = sorted((self.min_len.value(), self.max_len.value()))
        found = hcw_dict.build_off(puz, self.index, targets, lo, hi, self.freeform.isChecked(), limit=600)
        flt = self.build_filter.text().strip().upper()
        if flt:
            found = [p for p in found if flt in p.word]
        what = (f"{puz.number(e)} {e.direction} ({puz.answer(e)})" if targets else "any word in the puzzle")
        self.build_label.setText(f"<b>{len(found)}</b> word(s) that cross {what}.")
        nums = puz.numbering()
        for pl in found:
            n = nums.get((pl.row, pl.col))
            where = f"{pl.direction} from row {pl.row + 1}, column {pl.col + 1}" + (f" (at {n})" if n else "")
            cross = f"{pl.crossings} crossing" + ("s" if pl.crossings != 1 else "")
            it = QListWidgetItem(f"{pl.word}    · {where} · {cross}")
            it.setData(Qt.ItemDataRole.UserRole, len(self.build_items))
            self.build_items.append(pl)
            lst.addItem(it)

    def _preview_build(self, it, _prev=None):
        if it is None:
            self.grid.preview = None
        else:
            pl = self.build_items[it.data(Qt.ItemDataRole.UserRole)]
            self.grid.preview = (pl.entry().cells(), pl.word)
        self.grid.update()

    def place_build(self):
        it = self.build_list.currentItem()
        if it is None:
            return
        pl = self.build_items[it.data(Qt.ItemDataRole.UserRole)]
        e = pl.entry()
        self.change("Place word", lambda: puz_place(self.puz, e, pl.word, ""))
        self.grid.select_entry(self.puz.find(e.cells(), e.direction))
        self.tabs.setCurrentIndex(0)
        self.clue_edit.setFocus()
        self.statusBar().showMessage(f"Placed {pl.word}.  Write its clue (or ask Claude), then Save word.", 8000)

    # ------------------------------------------------------------ clues tab
    def refresh_clues(self):
        puz = self.puz
        nums = puz.numbering()
        for d, lst in ((ACROSS, self.across_list), (DOWN, self.down_list)):
            lst.clear()
            for e in puz.sorted_entries(d):
                clue = e.clue.strip()
                it = QListWidgetItem(f"{nums.get((e.row, e.col), '?')}.  {clue or '(no clue yet)'}   [{puz.answer(e)}]")
                it.setData(Qt.ItemDataRole.UserRole, (e.row, e.col, e.direction, e.length))
                if not clue or "?" in puz.answer(e):
                    it.setForeground(QColor("#c62828"))
                lst.addItem(it)
        self.problem_list.clear()
        probs = puz.problems()
        for e, text in probs:
            it = QListWidgetItem(text)
            if e:
                it.setData(Qt.ItemDataRole.UserRole, (e.row, e.col, e.direction, e.length))
            self.problem_list.addItem(it)
        if not probs:
            self.problem_list.addItem("Nothing: every word is filled in and has a clue." if puz.entries
                                      else "No words yet.")

    def _pick_clue(self, it):
        key = it.data(Qt.ItemDataRole.UserRole)
        if not key:
            return
        r, c, d, n = key
        e = self.puz.find(Entry(r, c, d, n).cells(), d)
        if e:
            self.grid.select_entry(e)

    # ------------------------------------------------------------ Claude
    def crossings_for(self, cells, d):
        out, puz = [], self.puz
        seen = set()
        for rc in cells:
            x = puz.entry_at(*rc, other(d))
            if x and x.key() not in seen:
                seen.add(x.key())
                k = x.cells().index(rc)
                a = puz.answer(x)
                out.append(f"{a} (letter {k + 1} is shared)" + (f", clue: {x.clue.strip()}" if x.clue.strip() else ""))
        return out

    def _run_claude(self, kind, system, user, schema, on_done):
        if self.busy:
            return
        why = hcw_claude.unavailable()
        if why:
            QMessageBox.information(self, APP, "Claude suggestions are not set up yet.\n\n" + why)
            return
        state, _txt = hcw_claude.signin_state()
        if state == "none":
            if QMessageBox.question(self, APP, "Claude suggestions need you signed in to Claude.  Sign in now?") \
                    == QMessageBox.StandardButton.Yes:
                self.sign_in()
            return
        if self.client is None or self.client.model != self.settings["model"]:
            if self.client:
                threading.Thread(target=self.client.close, daemon=True).start()
            self.client = hcw_claude.ClaudeClient(self.settings["model"])
        self.busy = True
        self.cancel_flag = False
        self.claude_list.clear()
        self.stop_btn.setEnabled(True)
        self.update_buttons()
        starting = not self.client._alive()
        self.claude_status.setText("Starting Claude's container (the very first time builds it: minutes)…"
                                   if starting else f"Asking Claude for {kind}…")
        br = Bridge()
        self._bridge = br
        br.text.connect(lambda t: self.claude_status.setText(f"Claude is writing {kind}… ({len(t)} characters)"))
        br.done.connect(lambda res: (self._claude_end(), on_done(res)))
        br.failed.connect(lambda msg: (self._claude_end(), self.claude_status.setText(msg)))
        client = self.client

        def work():
            try:
                res = client.generate_json(system, user, schema, on_text=br.text.emit,
                                           cancel=lambda: self.cancel_flag)
                br.done.emit(res)
            except Exception as exc:                # shown to the person
                br.failed.emit(str(exc))
        threading.Thread(target=work, daemon=True).start()

    def _claude_end(self):
        self.busy = False
        self.stop_btn.setEnabled(False)
        self.update_buttons()

    def stop_claude(self):
        self.cancel_flag = True
        if self.client:
            self.client.stop()
        self.claude_status.setText("Stopped.")

    def ask_words(self):
        cells, d = self.grid.sel, self.grid.sel_dir
        if len(cells) < 2:
            return
        pat = self.puz.pattern(cells)
        sysm, user, schema = hcw_claude.words_prompt(pat, self.puz.theme, self.diff_combo.currentText(),
                                                     self.crossings_for(cells, d), self.puz.placed_words())
        self._ask_sel = (tuple(cells), d, pat)

        def done(res):
            if self.cancel_flag:
                return
            items = res.get("suggestions") or []
            self.claude_list.clear()
            good = 0
            for s in items:
                if not isinstance(s, dict):
                    continue
                a = hcw_claude.clean_answer(s.get("answer", ""))
                clue = str(s.get("clue", "")).strip()
                ok = hcw_claude.fits(a, pat)
                indict = self.index and a in self.index
                it = QListWidgetItem(f"{a}  —  {clue}" + ("" if indict or not ok else "   (not in the dictionary)"))
                it.setData(Qt.ItemDataRole.UserRole, ("word", a, clue, pat))
                if not ok:
                    it.setForeground(QColor("#999999"))
                    it.setToolTip(f"Does not fit {pat}")
                    it.setText(f"{a}  —  {clue}   (does not fit {pat})")
                else:
                    good += 1
                self.claude_list.addItem(it)
            note = f"{good} of {len(items)} fit {pat}.  Click one to use it."
            if res.get("_cut"):
                note = "Claude's answer could not be read as JSON:\n" + res.get("_raw", "")[:400]
            self.claude_status.setText(note + self._cost())
        self._run_claude("words and clues", sysm, user, schema, done)

    def ask_clues(self):
        cells, d = self.grid.sel, self.grid.sel_dir
        ans = self.answer_edit.text().upper()
        if len(ans) != len(cells) or "?" in ans:
            self.claude_status.setText("Fill in the whole answer first (or use Suggest words + clues).")
            return
        sysm, user, schema = hcw_claude.clues_prompt(ans, self.puz.theme, self.diff_combo.currentText(),
                                                     self.crossings_for(cells, d))

        def done(res):
            if self.cancel_flag:
                return
            self.claude_list.clear()
            for clue in res.get("clues") or []:
                clue = str(clue).strip()
                if clue:
                    it = QListWidgetItem(clue)
                    it.setData(Qt.ItemDataRole.UserRole, ("clue", ans, clue, ""))
                    self.claude_list.addItem(it)
            note = "Click a clue to use it." if self.claude_list.count() else "Claude gave no clues."
            if res.get("_cut"):
                note = "Claude's answer could not be read as JSON:\n" + res.get("_raw", "")[:400]
            self.claude_status.setText(note + self._cost())
        self._run_claude("clues", sysm, user, schema, done)

    def _cost(self):
        c = self.client and self.client.last_cost
        return f"  (cost ${c:.3f})" if c else ""

    def _use_claude(self, it):
        data = it.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, a, clue, pat = data
        if kind == "word":
            if not hcw_claude.fits(a, pat):
                return
            if self.puz.pattern(self.grid.sel) != pat:
                self.claude_status.setText("The selection changed since Claude was asked.")
                return
            self.answer_edit.setText(a)
            self.grid.preview = (self.grid.sel, a)
            self.grid.update()
        self.clue_edit.setPlainText(clue)
        self.save_btn.setFocus()

    def sign_in(self):
        import hcw_signin
        why = hcw_claude.unavailable()
        if why:
            QMessageBox.information(self, APP, why)
            return
        if self.client:
            self.client.close()            # a new sign-in needs a new container
            self.client = None
        hcw_signin.SigninDialog(self).exec()
        self.update_signin()

    def update_signin(self):
        if hcw_claude.unavailable():
            self.signin_label.setText("Claude: not set up")
        else:
            self.signin_label.setText(hcw_claude.signin_state()[1])

    def _set_model(self, key):
        self.settings["model"] = key
        self.settings.save()

    # ------------------------------------------------------------ files
    def maybe_save(self):
        if self.undo.isClean():
            return True
        r = QMessageBox.question(self, APP, "Save the changes to this puzzle first?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                                 QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard

    def new_puzzle(self):
        if not self.maybe_save():
            return
        dlg = SizeDialog(self, "New puzzle", self.settings["width"], self.settings["height"])
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.settings.update(width=dlg.w.value(), height=dlg.h.value())
        self.settings.save()
        self.puz = Puzzle(dlg.w.value(), dlg.h.value())
        self.path = None
        self.undo.clear()
        self.reset_view()
        self.update_title()

    def start_dir(self):
        if self.path:
            return str(self.path.parent)
        DOCS.mkdir(parents=True, exist_ok=True)
        return str(DOCS)

    def open_dialog(self):
        if not self.maybe_save():
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Open a puzzle", self.start_dir(), "Hot Cross Words puzzles (*.json)")
        if fn:
            self.open_path(Path(fn))

    def open_path(self, path):
        try:
            puz = Puzzle.from_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, APP, f"Could not open {path}:\n{exc}")
            return False
        self.puz = puz
        self.path = path
        self.undo.clear()
        self._remember(path)
        self.reset_view()
        self.update_title()
        return True

    def _remember(self, path):
        rec = [str(path)] + [p for p in self.settings["recent"] if p != str(path)]
        self.settings["recent"] = rec[:10]
        self.settings.save()

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.settings["recent"]:
            a = self.recent_menu.addAction(p)
            a.triggered.connect(lambda _c=False, p=p: self.maybe_save() and self.open_path(Path(p)))
        if not self.settings["recent"]:
            self.recent_menu.addAction("(none)").setEnabled(False)

    def save(self):
        if self.path is None:
            return self.save_as()
        return self.write(self.path)

    def save_as(self):
        name = re.sub(r"[^\w\- ]", "", self.puz.title).strip() or "crossword"
        fn, _ = QFileDialog.getSaveFileName(self, "Save the puzzle", str(Path(self.start_dir()) / f"{name}.json"),
                                            "Hot Cross Words puzzles (*.json)")
        if not fn:
            return False
        if not fn.lower().endswith(".json"):
            fn += ".json"
        return self.write(Path(fn))

    def write(self, path):
        self._sync_details()
        try:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(self.puz.to_json(), encoding="utf-8")
            tmp.replace(path)
        except OSError as exc:
            QMessageBox.warning(self, APP, f"Could not save {path}:\n{exc}")
            return False
        self.path = path
        self.undo.setClean()
        self._remember(path)
        self.update_title()
        self.statusBar().showMessage(f"Saved {path}", 6000)
        return True

    def _sync_details(self):
        for w, attr in ((self.title_edit, "title"), (self.author_edit, "author"), (self.theme_edit, "theme")):
            self._set_detail(attr, w.text())

    def export_pdf(self, what):
        self._sync_details()
        if not self.puz.entries:
            QMessageBox.information(self, APP, "The puzzle has no words yet.")
            return
        dlg = PdfDialog(self, self.settings, what)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        what = dlg.what()
        self.settings.update(page=dlg.page.currentData(), enumeration=dlg.enum.isChecked(),
                             unused=dlg.unused.currentData())
        self.settings.save()
        todo = [t for _e, t in self.puz.problems()]
        if todo and QMessageBox.question(self, APP, f"The puzzle still has {len(todo)} thing(s) to do, e.g.:\n\n"
                                         + "\n".join(todo[:5]) + "\n\nSave the PDF anyway?") \
                != QMessageBox.StandardButton.Yes:
            return
        base = re.sub(r"[^\w\- ]", "", self.puz.title).strip() or (self.path.stem if self.path else "crossword")
        suffix = {hcw_pdf.PUZZLE: "", hcw_pdf.SOLUTION: " - solution", hcw_pdf.BOTH: " - puzzle and solution"}[what]
        fn, _ = QFileDialog.getSaveFileName(self, "Save as PDF", str(Path(self.start_dir()) / f"{base}{suffix}.pdf"),
                                            "PDF (*.pdf)")
        if not fn:
            return
        if not fn.lower().endswith(".pdf"):
            fn += ".pdf"
        try:
            hcw_pdf.export(self.puz, fn, what, self.settings["page"], self.settings["enumeration"],
                           self.settings["unused"])
        except Exception as exc:
            QMessageBox.warning(self, APP, f"Could not save the PDF:\n{exc}")
            return
        self.statusBar().showMessage(f"Saved {fn}", 8000)

    def resize_grid(self):
        dlg = SizeDialog(self, "Grid size", self.puz.width, self.puz.height,
                         "The grid keeps its top-left corner; words that no longer fit are removed.")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new = self.puz.resized(dlg.w.value(), dlg.h.value())
        lost = len(self.puz.entries) - len(new.entries)
        if lost and QMessageBox.question(self, APP, f"{lost} word(s) no longer fit and will be removed.  Go ahead?") \
                != QMessageBox.StandardButton.Yes:
            return

        def apply():
            self.puz.__dict__.update(new.__dict__)
        self.change("Grid size", apply)
        g = self.grid
        if not self.puz.inside(*g.cursor):
            g.cursor = (0, 0)
        g.set_selection([rc for rc in g.sel if self.puz.inside(*rc)] or [g.cursor], g.sel_dir)
        self.settings.update(width=dlg.w.value(), height=dlg.h.value())
        self.settings.save()

    # ------------------------------------------------------------ help
    def show_help(self):
        QMessageBox.information(self, "How to make a puzzle", HELP)

    def show_about(self):
        QMessageBox.about(self, APP, f"<b>{APP}</b><br>A crossword puzzle creator.<br><br>"
                          f"Dictionary: {len(self.index or []):,} words from "
                          f"{hcw_dict.SOURCES[self.settings['source']][0]} word lists"
                          + (f" + {self.settings['extra_file']}" if self.settings['extra_file'] else "") +
                          ".<br>Claude suggestions run in Hot Cross Words' own container "
                          "(claude-hot-cross-words-docker).")

    def closeEvent(self, ev):
        if not self.maybe_save():
            ev.ignore()
            return
        if self.client:
            self.client.close()
        ev.accept()


def puz_place(puz, e, ans, clue):
    return puz.place(e, ans, clue)


HELP = """Grid
• Puzzle ▸ Grid size… (or File ▸ New puzzle…) sets the squares across and down.
• Drag along a row or column to select squares (or click one square, then Shift+click another).
• Black out squares you won't use: select them and press Black out squares (Ctrl+B), or press "." on a square.  Puzzle ▸ Symmetric black squares mirrors each one.
• Squares that are in no word show grey; in the PDF they are left out (or blacked out, as you choose).

Words and clues
• With squares selected, type the answer and its clue on the Word tab and press Add word (Enter).  A "?" leaves a square empty to fill in later.
• You can also type letters straight into the grid; Space turns the direction, Tab moves to the next word.
• "Dictionary words that fit" lists English words matching the selected squares, best first: those that leave every crossing word fillable.
• The Build on tab lists dictionary words that cross the words already placed and fit the grid.  Double-click one to place it, then write its clue.
• Ask Claude: Suggest words + clues gives answers that fit the selected squares, each with a clue; Suggest clues writes clues for the answer you have.  Sign in first (Claude ▸ Sign in…).
• Puzzle ▸ Make words of every open run turns a grid laid out with black squares into words to fill.

Saving
• File ▸ Save keeps the puzzle as a JSON file (grid, words, clues, title, author, theme).
• File ▸ Save puzzle as PDF… makes the puzzle to solve; Save solution as PDF… adds the answers (the dialog can also put both in one file).
• The Clues tab lists every clue and what is still to do."""


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--check":
        import subprocess
        sys.exit(subprocess.call([sys.executable, str(HERE / "_hcw_check.py"), *sys.argv[2:]]))
    os.environ.setdefault("RESOURCE_NAME", "hot-cross-words")
    if WINDOWS:            # its own taskbar button and icon, not pythonw's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HotCrossWords")
        except (AttributeError, OSError):
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setDesktopFileName("hot-cross-words")
    app.setWindowIcon(QIcon(str(ICON)))
    path = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    win = MainWindow(path)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
