"""Save a puzzle as PDF: the blank puzzle to solve, the solution, or both.

Page 1 has the title, the grid and as many clues as fit; the clues flow on in
columns over later pages.  The solution is the filled grid with each clue's
answer after it.  Drawn with Qt's own PDF writer (no other packages).
"""
from __future__ import annotations

from PyQt6.QtCore import QMarginsF, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from hcw_model import ACROSS, DOWN
from hcw_paths import SANS, SERIF, font

PAGES = {"letter": ("Letter", QPageSize.PageSizeId.Letter), "a4": ("A4", QPageSize.PageSizeId.A4)}
PUZZLE, SOLUTION, BOTH = "puzzle", "solution", "both"


UNUSED = {"hide": "Leave them out (no outline)", "black": "Black them out"}


def export(puz, path, what=PUZZLE, page="letter", enumeration=True, unused="hide"):
    w = QPdfWriter(path)
    w.setResolution(300)
    w.setTitle(puz.title or "Crossword")
    w.setCreator("Hot Cross Words")
    w.setPageLayout(QPageLayout(QPageSize(PAGES.get(page, PAGES["letter"])[1]),
                                QPageLayout.Orientation.Portrait, QMarginsF(15, 15, 15, 15),
                                QPageLayout.Unit.Millimeter))
    p = QPainter(w)
    try:
        parts = {PUZZLE: [False], SOLUTION: [True], BOTH: [False, True]}[what]
        for i, solved in enumerate(parts):
            if i:
                w.newPage()
            _draw(p, w, puz, solved, enumeration, unused)
    finally:
        p.end()


def _font(family, size, bold=False):
    return font(family, size, bold)


def _draw(p, writer, puz, solved, enumeration, unused):
    dpi = writer.resolution()
    pt = dpi / 72.0
    page = QRectF(writer.pageLayout().paintRectPixels(dpi))
    page.moveTo(0, 0)
    y = 0.0
    # ---- heading
    title = puz.title.strip() or "Crossword"
    if solved:
        title += " — Solution"
    f = font(SERIF, 18, True)
    p.setFont(f)
    p.setPen(Qt.GlobalColor.black)
    h = QFontMetricsF(f, writer).height()
    p.drawText(QRectF(0, y, page.width(), h), Qt.AlignmentFlag.AlignHCenter, title)
    y += h
    sub = puz.author.strip() and f"by {puz.author.strip()}"
    if sub:
        f2 = font(SERIF, 11)
        f2.setItalic(True)
        p.setFont(f2)
        h2 = QFontMetricsF(f2, writer).height()
        p.drawText(QRectF(0, y, page.width(), h2), Qt.AlignmentFlag.AlignHCenter, sub)
        y += h2
    y += 8 * pt
    # ---- grid: at most the page width and 55% of its height
    used = puz.used_cells()
    nums = puz.numbering()
    rows, cols = range(puz.height), range(puz.width)
    full = all((r, c) in used or puz.is_block(r, c) for r in rows for c in cols)
    if unused == "hide" and used and not full:      # only the part the words occupy
        rows = range(min(r for r, _ in used), max(r for r, _ in used) + 1)
        cols = range(min(c for _, c in used), max(c for _, c in used) + 1)
    cs = min(page.width() / len(cols), page.height() * 0.55 / len(rows), 36 * pt)
    gw, gh = cs * len(cols), cs * len(rows)
    x0 = (page.width() - gw) / 2 - cols[0] * cs
    y -= rows[0] * cs
    fnum = _font(SANS, max(4.5, cs / pt * 0.28))
    flet = _font(SANS, max(6, cs / pt * 0.55), True)
    thin = QPen(Qt.GlobalColor.black, max(1.0, 0.6 * pt))
    for r in rows:
        for c in cols:
            rect = QRectF(x0 + c * cs, y + r * cs, cs, cs)
            spare = (r, c) not in used and not puz.is_block(r, c)
            if spare and unused == "hide":
                continue
            dark = puz.is_block(r, c) or spare
            p.setPen(thin)
            p.setBrush(QColor("black") if dark else QColor("white"))
            p.drawRect(rect)
            if dark:
                continue
            n = nums.get((r, c))
            if n:
                p.setFont(fnum)
                p.drawText(rect.adjusted(cs * 0.06, cs * 0.02, 0, 0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, str(n))
            if solved and puz.letter(r, c):
                p.setFont(flet)
                p.drawText(rect.adjusted(0, cs * 0.12, 0, 0), Qt.AlignmentFlag.AlignCenter, puz.letter(r, c))
    y += rows[0] * cs                               # back to the grid's top edge
    x0 += cols[0] * cs
    if unused != "hide" or full:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(Qt.GlobalColor.black, 1.6 * pt))
        p.drawRect(QRectF(x0, y, gw, gh))
    y += gh + 12 * pt
    # ---- clues, flowing down columns and over pages
    items = []
    for d, head in ((ACROSS, "ACROSS"), (DOWN, "DOWN")):
        es = puz.sorted_entries(d)
        if not es:
            continue
        items.append(("head", head, ""))
        for e in es:
            text = e.clue.strip() or "—"
            if enumeration:
                text += f" ({e.length})"
            if solved:
                text += f"  —  {puz.answer(e).replace('?', '_')}"
            items.append(("clue", str(nums.get((e.row, e.col), "")), text))
    ncols = 3 if page.width() / pt > 480 else 2
    gap = 14 * pt
    colw = (page.width() - gap * (ncols - 1)) / ncols
    fh = _font(SANS, 10.5, True)
    fc = _font(SERIF, 9.5)
    fcn = _font(SERIF, 9.5, True)
    mc = QFontMetricsF(fc, writer)
    numw = mc.horizontalAdvance("000 ")
    col, top = 0, y
    cy = top
    wrap = Qt.TextFlag.TextWordWrap
    for kind, a, b in items:
        if kind == "head":
            hh = QFontMetricsF(fh, writer).height() * 1.5
            need = hh + mc.height() * 2          # never strand a heading
        else:
            hh = mc.boundingRect(QRectF(0, 0, colw - numw, 1e6), int(wrap), b).height() + 2 * pt
            need = hh
        if cy + need > page.height():
            col += 1
            if col >= ncols:
                writer.newPage()
                col, top = 0, 0.0
            cy = top
        cx = col * (colw + gap)
        if kind == "head":
            p.setFont(fh)
            p.drawText(QRectF(cx, cy, colw, hh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, a)
        else:
            p.setFont(fcn)
            p.drawText(QRectF(cx, cy, numw, hh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, a)
            p.setFont(fc)
            p.drawText(QRectF(cx + numw, cy, colw - numw, hh),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop) | int(wrap), b)
        cy += hh
