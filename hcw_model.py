"""The puzzle: a grid of squares, the words placed on it, and their clues.

The grid is the truth for letters.  A word (Entry) is a position, a direction
and a length, plus its clue; its answer is read from the grid, so typing into a
square changes every word through it.

Saved as plain JSON (see to_json / README.md):

    {"format": "hot-cross-words", "version": 1,
     "title": "...", "author": "...", "theme": "...",
     "width": 15, "height": 15,
     "grid": ["#....", ...],          one string a row: "#" black, "." empty, A-Z letter
     "words": [{"number": 1, "direction": "across", "row": 0, "col": 0,
                "length": 5, "answer": "HELLO", "clue": "..."}, ...]}

"number" and "answer" are written for readers of the file; on loading, the
answer fills the grid only where the "grid" rows leave a square empty.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

ACROSS, DOWN = "across", "down"
BLOCK = "#"
FORMAT = "hot-cross-words"
VERSION = 1
MAX_SIZE = 30


def step(direction):
    return (0, 1) if direction == ACROSS else (1, 0)


def other(direction):
    return DOWN if direction == ACROSS else ACROSS


@dataclass
class Entry:
    row: int
    col: int
    direction: str
    length: int
    clue: str = ""

    def cells(self):
        dr, dc = step(self.direction)
        return [(self.row + dr * i, self.col + dc * i) for i in range(self.length)]

    def key(self):
        return (self.row, self.col, self.direction)


def line_cells(a, b):
    """The squares from a to b if they share a row or column, else None.
    Returns (cells, direction); a single square counts as across."""
    (r0, c0), (r1, c1) = a, b
    if r0 == r1:
        lo, hi = sorted((c0, c1))
        return [(r0, c) for c in range(lo, hi + 1)], ACROSS
    if c0 == c1:
        lo, hi = sorted((r0, r1))
        return [(r, c0) for r in range(lo, hi + 1)], DOWN
    return None, None


class Puzzle:
    def __init__(self, width=15, height=15):
        self.width = max(2, min(MAX_SIZE, int(width)))
        self.height = max(2, min(MAX_SIZE, int(height)))
        self.grid = [["" for _ in range(self.width)] for _ in range(self.height)]
        self.entries: list[Entry] = []
        self.title = ""
        self.author = ""
        self.theme = ""

    # ------------------------------------------------------------ squares
    def inside(self, r, c):
        return 0 <= r < self.height and 0 <= c < self.width

    def get(self, r, c):
        return self.grid[r][c] if self.inside(r, c) else BLOCK

    def is_block(self, r, c):
        return self.get(r, c) == BLOCK

    def letter(self, r, c):
        v = self.get(r, c)
        return v if v and v != BLOCK else ""

    def set_letter(self, r, c, ch):
        if self.inside(r, c) and self.grid[r][c] != BLOCK:
            self.grid[r][c] = (ch or "").upper()[:1]

    def mirror(self, r, c):
        return self.height - 1 - r, self.width - 1 - c

    def set_block(self, cells, on=True, symmetric=False):
        """Black out (or open) squares; words through a new black square are
        removed.  Returns the removed entries."""
        todo = set(cells)
        if symmetric:
            todo |= {self.mirror(r, c) for r, c in cells}
        for r, c in todo:
            if self.inside(r, c):
                self.grid[r][c] = BLOCK if on else ""
        removed = []
        if on:
            removed = [e for e in self.entries if any(rc in todo for rc in e.cells())]
            self.entries = [e for e in self.entries if e not in removed]
        return removed

    # ------------------------------------------------------------ words
    def answer(self, e):
        return "".join(self.letter(r, c) or "?" for r, c in e.cells())

    def pattern(self, cells):
        return "".join(self.letter(r, c) or "?" for r, c in cells)

    def fits(self, e):
        return all(self.inside(r, c) and not self.is_block(r, c) for r, c in e.cells())

    def entry_at(self, r, c, direction):
        for e in self.entries:
            if e.direction == direction and (r, c) in e.cells():
                return e
        return None

    def entries_at(self, r, c):
        return [e for e in self.entries if (r, c) in e.cells()]

    def find(self, cells, direction):
        if not cells:
            return None
        r, c = cells[0]
        for e in self.entries:
            if e.key() == (r, c, direction) and e.length == len(cells):
                return e
        return None

    def conflicts(self, e, answer):
        """[(cell, old letter, new letter)] where answer would change a letter."""
        out = []
        for (r, c), ch in zip(e.cells(), answer):
            old = self.letter(r, c)
            if ch not in "?" and old and old != ch:
                out.append(((r, c), old, ch))
        return out

    def place(self, e, answer=None, clue=None):
        """Add e (replacing words in the same direction that share a square with
        it) and write answer's letters ('?' leaves a square as it is).  Returns
        the replaced entries; the existing entry with the same squares keeps its
        clue unless clue is given."""
        if not self.fits(e):
            raise ValueError("A word cannot cover a black square or leave the grid.")
        cells = set(e.cells())
        same = self.find(e.cells(), e.direction)
        replaced = [x for x in self.entries
                    if x is not same and x.direction == e.direction and cells & set(x.cells())]
        self.entries = [x for x in self.entries if x not in replaced]
        if same is None:
            self.entries.append(e)
            same = e
        if clue is not None:
            same.clue = clue
        if answer:
            for (r, c), ch in zip(same.cells(), answer.upper()):
                if ch.isalpha():
                    self.grid[r][c] = ch
        return replaced

    def remove(self, e, clear_letters=False):
        self.entries = [x for x in self.entries if x is not e]
        if clear_letters:
            used = {rc for x in self.entries for rc in x.cells()}
            for r, c in e.cells():
                if (r, c) not in used:
                    self.set_letter(r, c, "")

    def used_cells(self):
        return {rc for e in self.entries for rc in e.cells()}

    def placed_words(self):
        return {self.answer(e) for e in self.entries if "?" not in self.answer(e)}

    # ------------------------------------------------------------ numbering
    def numbering(self):
        """{(r, c): n} for squares that start a word, in reading order."""
        starts = sorted({(e.row, e.col) for e in self.entries})
        return {rc: i + 1 for i, rc in enumerate(starts)}

    def number(self, e):
        return self.numbering().get((e.row, e.col), 0)

    def sorted_entries(self, direction):
        nums = self.numbering()
        return sorted((e for e in self.entries if e.direction == direction),
                      key=lambda e: nums.get((e.row, e.col), 0))

    # ------------------------------------------------------------ runs
    def runs(self, direction, filled_only=False):
        """Maximal runs (length >= 2) of open squares, or of lettered squares."""
        out = []
        dr, dc = step(direction)
        outer = range(self.height) if direction == ACROSS else range(self.width)
        inner = self.width if direction == ACROSS else self.height
        for a in outer:
            cur = []
            for b in range(inner + 1):
                r, c = (a, b) if direction == ACROSS else (b, a)
                ok = b < inner and not self.is_block(r, c) and (not filled_only or self.letter(r, c))
                if ok:
                    cur.append((r, c))
                else:
                    if len(cur) >= 2:
                        out.append(list(cur))
                    cur = []
        return out

    def make_words_for_runs(self):
        """A word for every run of open squares (classic grids).  Returns how many were added."""
        n = 0
        for d in (ACROSS, DOWN):
            for cells in self.runs(d):
                if self.find(cells, d) is None:
                    r, c = cells[0]
                    self.place(Entry(r, c, d, len(cells)))
                    n += 1
        return n

    # ------------------------------------------------------------ checks
    def problems(self):
        """[(entry or None, text)] for the Check list."""
        out = []
        nums = self.numbering()
        for d in (ACROSS, DOWN):
            for e in self.sorted_entries(d):
                lab = f"{nums.get((e.row, e.col), '?')} {d}"
                a = self.answer(e)
                if "?" in a:
                    out.append((e, f"{lab}: {a.count('?')} square(s) still empty"))
                if not e.clue.strip():
                    out.append((e, f"{lab}: no clue yet"))
                dr, dc = step(d)
                if self.letter(e.row - dr, e.col - dc) or self.letter(e.row + dr * e.length, e.col + dc * e.length):
                    out.append((e, f"{lab}: runs into a neighbouring letter"))
        for d in (ACROSS, DOWN):
            for cells in self.runs(d, filled_only=True):
                covered = any(e.direction == d and set(cells) <= set(e.cells()) for e in self.entries)
                if not covered:
                    r, c = cells[0]
                    word = self.pattern(cells)
                    out.append((None, f"Letters {word} ({d} from row {r + 1}, column {c + 1}) are not a word with a clue"))
        return out

    # ------------------------------------------------------------ resize
    def resized(self, width, height):
        """A copy at the new size, kept from the top-left; words that no longer fit are dropped."""
        p = Puzzle(width, height)
        p.title, p.author, p.theme = self.title, self.author, self.theme
        for r in range(min(self.height, p.height)):
            for c in range(min(self.width, p.width)):
                p.grid[r][c] = self.grid[r][c]
        p.entries = [Entry(e.row, e.col, e.direction, e.length, e.clue) for e in self.entries
                     if all(p.inside(r, c) for r, c in e.cells())]
        return p

    # ------------------------------------------------------------ JSON
    def to_dict(self):
        nums = self.numbering()
        words = []
        for d in (ACROSS, DOWN):
            for e in self.sorted_entries(d):
                words.append({"number": nums.get((e.row, e.col), 0), "direction": d,
                              "row": e.row, "col": e.col, "length": e.length,
                              "answer": self.answer(e), "clue": e.clue})
        return {"format": FORMAT, "version": VERSION,
                "title": self.title, "author": self.author, "theme": self.theme,
                "width": self.width, "height": self.height,
                "grid": ["".join(v if v else "." for v in row) for row in self.grid],
                "words": words}

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_dict(cls, d):
        if d.get("format") not in (FORMAT, None):
            raise ValueError("This is not a Hot Cross Words file.")
        p = cls(d.get("width", 15), d.get("height", 15))
        p.title, p.author, p.theme = d.get("title", ""), d.get("author", ""), d.get("theme", "")
        for r, row in enumerate((d.get("grid") or [])[:p.height]):
            for c, ch in enumerate(row[:p.width]):
                p.grid[r][c] = BLOCK if ch == BLOCK else (ch.upper() if ch.isalpha() else "")
        for w in d.get("words") or []:
            e = Entry(int(w["row"]), int(w["col"]), w.get("direction", ACROSS), int(w["length"]),
                      w.get("clue", ""))
            if e.direction not in (ACROSS, DOWN) or e.length < 1 or not p.fits(e):
                continue
            for (r, c), ch in zip(e.cells(), (w.get("answer") or "").upper()):
                if ch.isalpha() and not p.letter(r, c):
                    p.grid[r][c] = ch
            if p.find(e.cells(), e.direction) is None:
                p.entries.append(e)
        return p

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(json.loads(text))

    def copy(self):
        return Puzzle.from_dict(self.to_dict())
