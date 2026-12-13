"""The English dictionary: word lists, pattern matching and placement suggestions.

Hot Cross Words does not include word lists.  It reads the American and British
SCOWL lists where they are: the system's /usr/share/dict (Debian/Ubuntu packages
wamerican and wbritish), or the words/ folder beside this file, where the person
saves the lists downloaded from SCOWL's site (see NO_WORDS_TEXT); plus any
plain-text file with one word a line.  Words with capitals (names), apostrophes
or digits are left out unless proper nouns are asked for; accents are dropped.

Matching uses one bitset (a Python int) per length, position and letter, so a
pattern like "?A??E" is the AND of two ints and its count is one bit_count().
"""
from __future__ import annotations

import os
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from hcw_model import ACROSS, DOWN, Entry, other, step

LINUX = sys.platform.startswith("linux")
# Debian/Ubuntu's word lists; other systems have none of their own under these names.
SYSTEM_DICT = Path("/usr/share/dict") if LINUX else None
WORDS_DIR = Path(os.environ.get("HOT_CROSS_WORDS_WORDS")
                 or Path(__file__).resolve().parent / "words")

WORDS_PAGE = "https://app.aspell.net/create"
_DL = ("https://app.aspell.net/create?max_size=60&spelling={sp}&max_variant=0"
       "&diacritic=strip&special=hacker&download=wordlist&encoding=utf-8&format=inline")
# name -> (label, where to download it)
LISTS = {
    "american-english": ("American English", _DL.format(sp="US")),
    "british-english": ("British English", _DL.format(sp="GBs")),
}
SOURCES = {
    "american": ("American English", ["american-english"]),
    "british": ("British English", ["british-english"]),
    "both": ("American + British English", ["american-english", "british-english"]),
}
NO_WORDS_TEXT = (
    "Hot Cross Words does not include word lists. Download the American and British "
    "English lists from SCOWL (Spell Checker Oriented Word Lists, by Kevin Atkinson): "
    "{page}\n"
    "American English: {american}\n"
    "British English: {british}\n"
    "Save them (your browser's Save Page As…, as plain text) in words/ as "
    "american-english.txt and british-english.txt. The lists are licensed separately "
    "by Kevin Atkinson under SCOWL's own licence (the notice at the top of each file); "
    "they are not covered by Hot Cross Words' licence. {linux}"
    "Without word lists, Hot Cross Words still makes puzzles; only the dictionary "
    "suggestions are missing.")


def no_words_text(page=WORDS_PAGE, american=LISTS["american-english"][1],
                  british=LISTS["british-english"][1]):
    linux = ("On Debian or Ubuntu, sudo apt install wamerican wbritish puts them in "
             "/usr/share/dict instead. " if LINUX else "")
    return NO_WORDS_TEXT.format(page=page, american=american, british=british, linux=linux)


def find_list(name):
    """Where the word list `name` is (system first, then words/), or None."""
    places = [SYSTEM_DICT / name] if SYSTEM_DICT else []
    for p in places + [WORDS_DIR / f"{name}.txt", WORDS_DIR / name]:
        if p.is_file():
            return str(p)
    return None


def source_paths(source):
    """(paths found, names missing) for a Dictionary-menu source."""
    found, missing = [], []
    for name in SOURCES.get(source, SOURCES[DEFAULT_SOURCE])[1]:
        p = find_list(name)
        (found.append(p) if p else missing.append(name))
    return found, missing


DEFAULT_SOURCE = "both"

# English letter frequency (per cent): words of common letters cross more easily.
FREQ = dict(zip("ETAOINSHRDLCUMWFGYPBVKJXQZ",
                [12.7, 9.1, 8.2, 7.5, 7.0, 6.7, 6.3, 6.1, 6.0, 4.3, 4.0, 2.8, 2.8, 2.4, 2.4,
                 2.2, 2.0, 2.0, 1.9, 1.5, 1.0, 0.8, 0.15, 0.15, 0.1, 0.07]))


def normalise(word, proper=False):
    w = word.strip()
    if not w or (not proper and w[0].isupper()):
        return None
    w = unicodedata.normalize("NFKD", w)
    w = "".join(ch for ch in w if not unicodedata.combining(ch))
    if not w.isascii() or not w.isalpha():
        return None
    return w.upper()


def letter_score(word):
    return sum(FREQ.get(ch, 0) for ch in word) / max(1, len(word))


class WordIndex:
    def __init__(self, words=(), max_len=30):
        self.max_len = max_len
        self.by_len: dict[int, list[str]] = {}
        self.bits: dict[int, list[dict[str, int]]] = {}
        self.words: set[str] = set()
        self.add(words)

    def add(self, words):
        new = sorted({w for w in words if w and 2 <= len(w) <= self.max_len} - self.words)
        for w in new:
            L = len(w)
            lst = self.by_len.setdefault(L, [])
            pos = self.bits.setdefault(L, [dict() for _ in range(L)])
            bit = 1 << len(lst)
            lst.append(w)
            for i, ch in enumerate(w):
                pos[i][ch] = pos[i].get(ch, 0) | bit
        self.words.update(new)

    @classmethod
    def from_files(cls, paths, proper=False, max_len=30):
        words, missing = set(), []
        for p in paths:
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    lines = fh.readlines()
                # SCOWL's downloads start with their licence notice, ended by "---"
                head = [k for k, line in enumerate(lines[:120]) if line.strip() == "---"]
                for line in lines[head[0] + 1:] if head else lines:
                        w = normalise(line, proper)
                        if w:
                            words.add(w)
            except OSError:
                missing.append(str(p))
        idx = cls(words, max_len)
        idx.missing = missing
        return idx

    def __len__(self):
        return len(self.words)

    def __contains__(self, w):
        return w.upper() in self.words

    def _mask(self, pattern):
        L = len(pattern)
        lst = self.by_len.get(L)
        if not lst:
            return 0, []
        m = (1 << len(lst)) - 1
        pos = self.bits[L]
        for i, ch in enumerate(pattern):
            if ch != "?":
                m &= pos[i].get(ch, 0)
                if not m:
                    break
        return m, lst

    def count(self, pattern):
        return self._mask(pattern.upper())[0].bit_count()

    def match(self, pattern, limit=None):
        m, lst = self._mask(pattern.upper())
        out = []
        while m and (limit is None or len(out) < limit):
            low = m & -m
            out.append(lst[low.bit_length() - 1])
            m ^= low
        return out


def load(source=DEFAULT_SOURCE, extra_file="", proper=False):
    paths, absent = source_paths(source)
    if extra_file:
        paths.append(extra_file)
    idx = WordIndex.from_files(paths, proper=proper)
    idx.absent = absent            # word lists not downloaded yet (names)
    return idx


# ---------------------------------------------------------------- slots
def crossing_slot(puz, r, c, direction):
    """The squares of the word through (r, c) in the other direction: its
    existing entry if there is one, else the run of open squares, or None."""
    d = other(direction)
    e = puz.entry_at(r, c, d)
    if e:
        return e.cells()
    dr, dc = step(d)
    cells = [(r, c)]
    rr, cc = r - dr, c - dc
    while puz.inside(rr, cc) and puz.letter(rr, cc):
        cells.insert(0, (rr, cc))
        rr, cc = rr - dr, cc - dc
    rr, cc = r + dr, c + dc
    while puz.inside(rr, cc) and puz.letter(rr, cc):
        cells.append((rr, cc))
        rr, cc = rr + dr, cc + dc
    return cells if len(cells) >= 2 else None


def rank_for_slot(puz, index, cells, direction, candidates, limit=400):
    """[(word, score, note)] best first.  A word scores well when every crossing
    word it would create still has dictionary words that fit (min count), then
    by common letters.  Words that make a crossing impossible go last."""
    open_cells = []
    for i, (r, c) in enumerate(cells):
        if not puz.letter(r, c):
            slot = crossing_slot(puz, r, c, direction)
            if slot and len(slot) >= 2:
                open_cells.append((i, slot, slot.index((r, c))))
    placed = puz.placed_words()
    out = []
    for w in candidates[:limit * 4]:
        if w in placed:
            continue
        worst = None
        for i, slot, k in open_cells:
            pat = list(puz.pattern(slot))
            pat[k] = w[i]
            n = index.count("".join(pat))
            worst = n if worst is None else min(worst, n)
        if worst is None:
            score, note = 1000 + letter_score(w), ""
        else:
            score = (min(worst, 50) * 10 if worst else -100) + letter_score(w)
            note = "blocks a crossing" if not worst else (f"{worst}+ crossings fit" if worst >= 50 else f"{worst} crossing fits" if worst == 1 else f"{worst} crossings fit")
        out.append((w, score, note))
    out.sort(key=lambda t: (-t[1], t[0]))
    return out[:limit]


# ---------------------------------------------------------------- building off
@dataclass
class Placement:
    row: int
    col: int
    direction: str
    word: str
    crossings: int

    def entry(self):
        return Entry(self.row, self.col, self.direction, len(self.word))


def build_off(puz, index, entries=None, min_len=3, max_len=10, freeform=True, limit=300):
    """Words that cross the given entries (default: all) and fit the grid.

    freeform: a new letter may not sit beside another letter across its line
    (criss-cross style), so no unintended two-letter words appear.  Without it,
    only black squares and the grid edge limit a placement."""
    entries = list(entries if entries is not None else puz.entries)
    placed = puz.placed_words()
    seen, found = set(), []
    for e in entries:
        d = other(e.direction)
        dr, dc = step(d)
        for (r0, c0) in e.cells():
            if not puz.letter(r0, c0):
                continue
            for L in range(max(2, min_len), max_len + 1):
                for j in range(L):                          # where the crossing is in the new word
                    sr, sc = r0 - dr * j, c0 - dc * j
                    cells = [(sr + dr * i, sc + dc * i) for i in range(L)]
                    if not all(puz.inside(r, c) and not puz.is_block(r, c) for r, c in cells):
                        continue
                    # nothing directly before or after the word
                    if puz.letter(sr - dr, sc - dc) or puz.letter(sr + dr * L, sc + dc * L):
                        continue
                    if puz.find(cells, d) or puz.entry_at(r0, c0, d):
                        continue
                    if freeform and not _clear_sides(puz, cells, d):
                        continue
                    pat = puz.pattern(cells)
                    key = (sr, sc, d, L)
                    if key in seen:
                        continue
                    seen.add(key)
                    fixed = sum(ch != "?" for ch in pat)
                    if fixed == L:
                        continue
                    for w in index.match(pat, limit=60):
                        if w not in placed:
                            found.append(Placement(sr, sc, d, w, fixed))
    found.sort(key=lambda p: (-p.crossings, -min(len(p.word), 7), -round(letter_score(p.word)), p.word))
    out, words = [], set()
    for p in found:                                 # one place per word: its best
        if p.word not in words:
            words.add(p.word)
            out.append(p)
        if len(out) >= limit:
            break
    return out


def _clear_sides(puz, cells, d):
    """No new letter has a lettered neighbour beside it (across the line)."""
    sr, sc = step(other(d))
    for r, c in cells:
        if puz.letter(r, c):
            continue
        if puz.letter(r - sr, c - sc) or puz.letter(r + sr, c + sc):
            return False
    return True
