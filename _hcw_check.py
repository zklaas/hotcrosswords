"""Offline checks for Hot Cross Words (`hot-cross-words --check`).

Runs with a temporary HOME, config, data and documents folder, and a stand-in
for claude-hot-cross-words-docker that replays Claude Code's stream-json, so no
Docker, sign-in or network is needed and nothing real is touched.
"""
import json
import os
import stat
import sys
import tempfile
import textwrap
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="hcw-check-"))
os.environ.update(HOME=str(TMP), USERPROFILE=str(TMP), APPDATA=str(TMP / "appdata"),
                  LOCALAPPDATA=str(TMP / "localappdata"), HOT_CROSS_WORDS_CONFIG=str(TMP / "config"),
                  HOT_CROSS_WORDS_DATA=str(TMP / "data"), HOT_CROSS_WORDS_DOCS=str(TMP / "docs"),
                  HOT_CROSS_WORDS_WORDS=str(TMP / "words"),
                  HOT_CROSS_WORDS_LAUNCHER=str(TMP / "fake-launcher"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

FAKE = r'''#!/usr/bin/env python3
import json, sys, re
def out(o): print(json.dumps(o), flush=True)
assert sys.argv[1] == "--serve", sys.argv
out({"type": "serve_ready"})
for line in sys.stdin:
    line = line.strip()
    if not line or line == "cancel":
        continue
    prompt = open(line, encoding="utf-8").read()
    m = re.search(r"pattern ([A-Z?]+)", prompt)
    if m:
        pat = m.group(1)
        words = [w for w in ["CABLE", "BADGE", "HELLO", "TOOLONGWORD"]]
        ans = {"suggestions": [{"answer": w.lower() if i == 0 else w, "clue": f"Clue for {w}"} for i, w in enumerate(words)]}
    else:
        ans = {"clues": ["Friendly greeting", "Hi there!"]}
    text = json.dumps(ans)
    out({"type": "system", "subtype": "init", "model": "stand-in"})
    out({"type": "stream_event", "event": {"type": "message_start"}})
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text[:10]}}})
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text[10:]}}})
    out({"type": "result", "subtype": "success", "result": text, "total_cost_usd": 0.001})
    out({"type": "serve_done", "rc": 0})
'''

passed, failed = 0, []


def check(name, cond, detail=""):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(f"{name} {detail}")
        print("FAIL:", name, detail)


def main():
    import hot_cross_words as app
    import hcw_claude
    import hcw_dict
    import hcw_pdf
    from hcw_model import ACROSS, DOWN, Entry, Puzzle, line_cells
    from PyQt6.QtWidgets import QApplication
    qa = QApplication.instance() or QApplication([])

    for p in (app.CONFIG, app.DOCS, hcw_claude.DATA, hcw_claude.LAUNCHER_DATA):
        if not str(p).startswith(str(TMP)):
            sys.exit(f"refusing: {p} is not under the temporary folder")

    # ---- model
    p = Puzzle(9, 7)
    check("size", (p.width, p.height) == (9, 7))
    check("line across", line_cells((1, 1), (1, 4))[1] == ACROSS and len(line_cells((1, 1), (1, 4))[0]) == 4)
    check("line down", line_cells((5, 2), (2, 2))[1] == DOWN)
    check("line diagonal", line_cells((0, 0), (2, 2))[0] is None)
    e = Entry(3, 1, ACROSS, 5)
    p.place(e, "HELLO", "Greeting")
    check("answer", p.answer(e) == "HELLO")
    d = Entry(1, 3, DOWN, 4)
    check("conflict found", p.conflicts(d, "ABCD") == [((3, 3), "L", "C")])
    p.place(d, "SALT", "Seasoning")
    check("crossing letter", p.letter(3, 3) == "L")
    check("numbering", p.numbering() == {(1, 3): 1, (3, 1): 2})
    p.set_letter(3, 3, "X")
    check("typing changes both words", p.answer(e) == "HEXLO" and p.answer(d) == "SAXT")
    p.set_letter(3, 3, "L")
    p.place(Entry(3, 0, ACROSS, 3), "?A?")
    check("overlap replaces same-direction word", len(p.sorted_entries(ACROSS)) == 1 and p.sorted_entries(ACROSS)[0].col == 0)
    p.place(Entry(3, 1, ACROSS, 5), None, "Greeting")
    rem = p.set_block([(3, 5)], True)
    check("block removes words", [x.direction for x in rem] == [ACROSS] and p.is_block(3, 5) and not p.is_block(3, 3))
    p.set_block([(0, 0)], True, symmetric=True)
    check("symmetric mirror", p.is_block(6, 8))
    p.set_block([(3, 5), (0, 0), (6, 8)], False)
    p.place(Entry(3, 1, ACROSS, 5), None, "Greeting")
    p.set_letter(0, 0, "Q")
    p.set_letter(0, 1, "Z")
    probs = p.problems()
    check("problems listed", any("not a word" in t for _e, t in probs), str(probs))
    p.set_letter(0, 0, "")
    p.set_letter(0, 1, "")
    q = Puzzle.from_json(p.to_json())
    check("JSON round trip", q.to_dict() == p.to_dict())
    js = json.loads(p.to_json())
    check("JSON readable fields", js["format"] == "hot-cross-words" and js["words"][0]["answer"] and "grid" in js)
    r = p.resized(5, 5)
    check("resize drops words", len(r.entries) < len(p.entries) or all(r.fits(x) for x in r.entries))
    g = Puzzle(5, 5)
    g.set_block([(0, 0), (4, 4)], True)
    n = g.make_words_for_runs()
    check("words for runs", n == 10, str(n))

    # ---- dictionary
    t = time.time()
    ix = hcw_dict.load()
    check("dictionary loaded", len(ix) > 30000, str(len(ix)))
    check("dictionary fast", time.time() - t < 5)
    check("no names by default", "PARIS" not in ix)
    ex = Puzzle.from_json((HERE / "examples" / "canadian-puns.json").read_text(encoding="utf-8"))
    check("example puzzle opens", (ex.width, ex.height) == (15, 15) and len(ex.entries) == 51,
          f"{ex.width}x{ex.height} {len(ex.entries)}")
    # word lists are not shipped: words/ holds downloads, with SCOWL's notice header
    check("no word lists shipped", not list((HERE / "words").glob("*english*"))
          and not (HERE / "data").exists())
    wd = Path(os.environ["HOT_CROSS_WORDS_WORDS"])
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "british-english.txt").write_text("Custom wordlist generated from x\nPermission\nstrip\n\n---\n"
                                            "colour\nharbour\nParis\n", encoding="utf-8")
    saved_sys = hcw_dict.SYSTEM_DICT
    hcw_dict.SYSTEM_DICT = TMP / "no-system-dict"
    found, absent = hcw_dict.source_paths("both")
    check("words/ found, other absent", found == [str(wd / "british-english.txt")] and absent == ["american-english"],
          str((found, absent)))
    bi = hcw_dict.load("both")
    check("SCOWL header skipped", sorted(bi.words) == ["COLOUR", "HARBOUR"] and bi.absent == ["american-english"],
          str(sorted(bi.words)))
    none = hcw_dict.load("american")
    check("no lists = empty index", len(none) == 0 and none.absent == ["american-english"])
    t = hcw_dict.no_words_text()
    check("how-to text", hcw_dict.WORDS_PAGE in t and "spelling=US" in t and "spelling=GBs" in t
          and "not covered" in t)
    hcw_dict.SYSTEM_DICT = saved_sys
    check("pattern match", "BADGE" in ix.match("?A??E") and all(len(w) == 5 for w in ix.match("?A??E")))
    check("count = match", ix.count("?A??E") == len(ix.match("?A??E")))
    small = hcw_dict.WordIndex(["CAT", "COT", "CUT", "DOG"])
    check("small index", small.match("C?T") == ["CAT", "COT", "CUT"] and small.count("D??") == 1)
    check("normalise accents", hcw_dict.normalise("café") == "CAFE" and hcw_dict.normalise("Paris") is None
          and hcw_dict.normalise("don't") is None)
    p2 = Puzzle(11, 11)
    p2.place(Entry(5, 3, ACROSS, 5), "HELLO", "Hi")
    b = hcw_dict.build_off(p2, ix)
    check("build off found", len(b) > 20, str(len(b)))
    ok = True
    for pl in b[:200]:
        cells = pl.entry().cells()
        if not all(p2.inside(*c) for c in cells) or pl.direction != DOWN:
            ok = False
        if not hcw_claude.fits(pl.word, p2.pattern(cells)):
            ok = False
    check("build off placements fit", ok)
    pl = b[0]
    p2.place(pl.entry(), pl.word, "")
    check("placed crossing", p2.answer(p2.entries[-1]) == pl.word)
    b2 = hcw_dict.build_off(p2, ix, freeform=True)
    clash = False
    for x in b2[:200]:
        for (rr, cc) in x.entry().cells():
            if not p2.letter(rr, cc):
                sr, sc = (1, 0) if x.direction == ACROSS else (0, 1)
                if p2.letter(rr - sr, cc - sc) or p2.letter(rr + sr, cc + sc):
                    clash = True
    check("freeform keeps sides clear", not clash)
    cells = [(5, c) for c in range(3, 8)]
    ranked = hcw_dict.rank_for_slot(p2, ix, cells, ACROSS, ix.match(p2.pattern(cells)))
    check("rank skips placed word", all(w != "HELLO" for w, _s, _n in ranked))

    # ---- claude helpers
    check("fits", hcw_claude.fits("CABLE", "?A??E") and not hcw_claude.fits("HELLO", "?A??E"))
    check("clean answer", hcw_claude.clean_answer("ice cream!") == "ICECREAM")
    check("extract json", hcw_claude.extract_json('```json\n{"a": 1}\n```') == {"a": 1})
    check("extract json junk", hcw_claude.extract_json("no json here").get("_cut"))
    _s, user, schema = hcw_claude.words_prompt("?A??E", "Animals", "Easy", ["HELLO (letter 2 is shared)"], {"HELLO"})
    check("words prompt", "?A??E" in user and "Animals" in user and "HELLO" in user and schema["required"] == ["suggestions"])
    sp = hcw_claude.StreamParser()
    for line in ['{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"{\\"x\\""}}}',
                 '{"type":"result","subtype":"success","result":"{\\"x\\": 2}"}']:
        sp.feed(line)
    check("stream parser", sp.done and json.loads(sp.text) == {"x": 2})

    # ---- PDF
    pz = Puzzle.from_json(p2.to_json())
    pz.title, pz.author = "Check puzzle", "Tester"
    for x in pz.entries:
        x.clue = "A clue that is long enough to wrap onto a second line in the narrow clue column " * 2
    for what in (hcw_pdf.PUZZLE, hcw_pdf.SOLUTION, hcw_pdf.BOTH):
        f = TMP / f"out-{what}.pdf"
        hcw_pdf.export(pz, str(f), what, "letter")
        data = f.read_bytes()
        check(f"pdf {what}", data.startswith(b"%PDF") and len(data) > 1500, str(len(data)))
    big = Puzzle(15, 15)
    big.make_words_for_runs()
    for x in big.entries:
        x.clue = "Clue " * 12
    hcw_pdf.export(big, str(TMP / "big.pdf"), hcw_pdf.BOTH, "a4")
    pages = (TMP / "big.pdf").read_bytes().count(b"/Type /Page\n") or (TMP / "big.pdf").read_bytes().count(b"/Type /Page")
    check("pdf flows to more pages", pages >= 3, str(pages))

    # ---- the window
    fake = TMP / "fake-launcher"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    creds = hcw_claude.CREDS
    creds.parent.mkdir(parents=True, exist_ok=True)
    creds.write_text(json.dumps({"claudeAiOauth": {"expiresAt": (time.time() + 3600) * 1000}}))
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QMessageBox
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a, **k: None)
    QMessageBox.warning = staticmethod(lambda *a, **k: None)
    w = app.MainWindow()
    w.resize(1300, 850)
    w.show()
    qa.processEvents()
    gv = w.grid
    check("window dictionary", w.index is not None and len(w.index) > 30000)
    gv.set_selection([(2, c) for c in range(1, 6)], ACROSS, cursor=(2, 1))
    qa.processEvents()
    w.refresh_dictionary()
    check("dictionary list fills", w.dict_list.count() > 50, str(w.dict_list.count()))
    w.answer_edit.setText("HELLO")
    w.clue_edit.setPlainText("Greeting")
    w.save_word()
    qa.processEvents()
    check("add word", len(w.puz.entries) == 1 and w.puz.answer(w.puz.entries[0]) == "HELLO")
    check("undo available", w.undo.canUndo())
    w.undo.undo()
    check("undo removes", len(w.puz.entries) == 0)
    w.undo.redo()
    check("redo restores", len(w.puz.entries) == 1 and w.puz.entries[0].clue == "Greeting")
    # drag a selection with the mouse
    cs, x0, y0 = gv.metrics()
    pt = lambda r, c: QPoint(int(x0 + (c + .5) * cs), int(y0 + (r + .5) * cs))
    QTest.mousePress(gv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt(0, 3))
    QTest.mouseMove(gv, pt(4, 3))
    QTest.mouseRelease(gv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt(4, 3))
    qa.processEvents()
    check("drag selects down", gv.sel_dir == DOWN and len(gv.sel) == 5, f"{gv.sel_dir} {len(gv.sel)}")
    check("pattern shown", "??L??" in w.sel_label.text(), w.sel_label.text())
    # typing letters into the grid
    gv.cursor = (0, 3)
    gv.setFocus()
    QTest.keyClicks(gv, "ab")
    check("typing in grid", w.puz.letter(0, 3) == "A" and w.puz.letter(1, 3) == "B")
    w.clear_letters()
    check("clear letters", not w.puz.letter(0, 3) and not w.puz.letter(2, 3))
    w.undo.undo()
    check("undo clear letters", w.puz.letter(0, 3) == "A" and w.puz.letter(2, 3) == "L")
    gv.set_selection([(0, 3), (1, 3)], DOWN, cursor=(0, 3))
    w.clear_letters()
    check("clear only selected", not w.puz.letter(1, 3) and w.puz.letter(2, 3) == "L")
    # build on
    gv.select_entry(w.puz.entries[0])
    w.tabs.setCurrentIndex(1)
    w.refresh_build()
    check("build on list", w.build_list.count() > 10, str(w.build_list.count()))
    w.build_list.setCurrentRow(0)
    check("build preview", gv.preview is not None)
    w.place_build()
    check("build placed", len(w.puz.entries) == 2)
    # black out with symmetry
    w.a_sym.setChecked(True)
    gv.set_selection([(8, 8)], ACROSS, cursor=(8, 8))
    w.set_blocks(True)
    check("symmetric blackout", w.puz.is_block(8, 8) and w.puz.is_block(w.puz.height - 9, w.puz.width - 9))
    # Claude through the stand-in
    gv.set_selection([(10, c) for c in range(0, 5)], ACROSS, cursor=(10, 0))
    w.puz.set_letter(10, 1, "A")
    w.puz.set_letter(10, 4, "E")
    w.on_selection()
    w.tabs.setCurrentIndex(0)
    w.ask_words()
    end = time.time() + 20
    while w.busy and time.time() < end:
        qa.processEvents()
        time.sleep(0.02)
    texts = [w.claude_list.item(i).text() for i in range(w.claude_list.count())]
    check("claude words", w.claude_list.count() == 4 and texts[0].startswith("CABLE"), f"{texts} {w.claude_status.text()}")
    check("claude non-fitting marked", any("does not fit" in t for t in texts))
    w._use_claude(w.claude_list.item(0))
    check("claude fills answer", w.answer_edit.text() == "CABLE" and "CABLE" in w.clue_edit.toPlainText())
    w.save_word()
    check("claude word added", any(w.puz.answer(x) == "CABLE" for x in w.puz.entries))
    w.ask_clues()
    end = time.time() + 20
    while w.busy and time.time() < end:
        qa.processEvents()
        time.sleep(0.02)
    check("claude clues", w.claude_list.count() == 2, w.claude_status.text())
    # save / open
    w.title_edit.setText("My puzzle")
    out = TMP / "docs" / "mine.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    check("save", w.write(out) and out.exists())
    check("saved title", json.loads(out.read_text())["title"] == "My puzzle")
    w2 = app.MainWindow(str(out))
    check("open", w2.puz.to_dict() == w.puz.to_dict())
    hcw_pdf.export(w.puz, str(TMP / "win.pdf"), hcw_pdf.BOTH)
    check("window pdf", (TMP / "win.pdf").stat().st_size > 1500)
    w.tabs.setCurrentIndex(2)
    w.refresh_clues()
    check("clues tab", w.across_list.count() + w.down_list.count() == len(w.puz.entries))
    if os.environ.get("HCW_SHOT"):
        w.tabs.setCurrentIndex(int(os.environ.get("HCW_TAB", "0")))
        qa.processEvents()
        w.grab().save(os.environ["HCW_SHOT"])
    w.undo.setClean()
    w2.undo.setClean()
    w.close()
    w2.close()

    print(f"{passed} passed, {len(failed)} failed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    finally:
        import shutil
        if not os.environ.get("HCW_KEEP"):
            shutil.rmtree(TMP, ignore_errors=True)
