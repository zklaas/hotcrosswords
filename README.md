# Hot Cross Words

<!-- classifier:ai-notice -->
> **Vibe-coded:** made by Zachary Klaas with Claude (an artificial intelligence system made by Anthropic) writing the code. See the AI disclosure in [LICENSE](LICENSE).

A crossword puzzle creator (PyQt6).

- **Grid**: set the squares across and down (File ▸ New puzzle…, Puzzle ▸ Grid size…). Drag along a
  row or column (or Shift+click) to select squares; black out the ones you won't use (Ctrl+B, or "."
  on a square). Puzzle ▸ Symmetric black squares mirrors each one, American-style.
- **Words and clues**: with squares selected, type the answer and clue on the **Word** tab and press
  *Add word*. "?" leaves a square to fill later; letters can also be typed straight into the grid
  (Space turns the direction, Tab goes to the next word). Puzzle ▸ Make words of every open run turns
  a grid laid out with black squares into words to fill.
- **Dictionary**: *Dictionary words that fit* lists English words matching the selected squares, those
  that leave every crossing word fillable first. The **Build on** tab lists words that cross the words
  already placed and fit the grid (optionally criss-cross style: no letters touching side by side);
  double-click to place one. Word lists: Dictionary menu (American, British or both, from
  `/usr/share/dict` where the system has them, else `words/`; plus any one-word-a-line file).
  Hot Cross Words does not include word lists: Dictionary ▸ Where to get word lists… says where to
  download them (SCOWL, licensed separately) and where to put them; see `words/README.txt`.
- **Claude**: *Suggest words + clues* asks Claude for answers that fit the selected squares, each with a
  clue (at Easy/Medium/Hard, using the puzzle's Theme and crossing words); *Suggest clues* writes clues
  for the answer you have. Claude runs in Hot Cross Words' own locked-down container,
  `claude-hot-cross-words-docker` (no tools, empty folder, Anthropic-only network): sign in once with
  Claude ▸ Sign in…. The first request builds its images (about 5 minutes).
- **Clues tab**: every clue, and a *Still to do* list (empty squares, missing clues, letters that are
  not part of a clued word, words running into neighbours).
- **Saving**: File ▸ Save writes a JSON file; File ▸ Save puzzle as PDF… (puzzle to solve), Save
  solution as PDF… (grid filled in, answers after the clues), or both in one file. Letter or A4;
  squares in no word are left out or blacked out.

## The JSON file

```json
{
  "format": "hot-cross-words", "version": 1,
  "title": "Bakery Morning", "author": "", "theme": "baking",
  "width": 11, "height": 11,
  "grid": ["...........", "...SUGAR..#", "..."],
  "words": [
    {"number": 1, "direction": "across", "row": 1, "col": 3, "length": 5,
     "answer": "SUGAR", "clue": "Sweet stuff in the bowl"}
  ]
}
```

`grid` has one string per row: `#` black, `.` empty, `A`–`Z` a letter. Rows and columns count from 0.
`number` and `answer` are written for anyone reading the file; on opening, the grid is the truth and
an answer only fills squares the grid leaves empty.

## Files

- `hot_cross_words.py` the window; `hcw_paths.py` folders and fonts per system; `hcw_model.py` puzzle + JSON; `hcw_dict.py` word lists, matching,
  ranking, build-off suggestions; `hcw_pdf.py` PDF; `hcw_claude.py` + `hcw_signin.py` Claude client
  and sign-in; `_hcw_check.py` offline checks (`hot-cross-words --check`, temporary HOME, stand-in
  launcher); `make_icon.py` the icon.
- `examples/` an example puzzle by Zachary Klaas, *Canadian Puns* (15×15, 51 words): open
  `canadian-puns.json` with File ▸ Open; `canadian-puns - puzzle and solution.pdf` is its PDF.
- `words/` where downloaded word lists go (`american-english.txt`, `british-english.txt`); none are included.
- Settings: `~/.config/hot-cross-words/settings.json` (Windows `%APPDATA%\HotCrossWords`, macOS
  `~/Library/Application Support/HotCrossWords`). Claude requests: `~/.local/share/hot-cross-words/claude`
  (Windows `%LOCALAPPDATA%\HotCrossWords\claude`, macOS the Application Support folder).
  Puzzles default to `~/Documents/HotCrossWords`.

## Install

Hot Cross Words runs on Linux, Windows and macOS. It needs Python 3.10 or newer and PyQt6; Claude's
suggestions also need Docker (Docker Desktop on Windows and macOS) and a Claude account.

- **Linux** (in a terminal, in this folder): `bash install-desktop.sh` (command, icon, menu entry, and
  the Claude launcher). PyQt6 from your system (`sudo apt install python3-pyqt6`) or pip.
- **Windows** (in PowerShell, in this folder): `powershell -ExecutionPolicy Bypass -File install.ps1`.
  See [WINDOWS.md](WINDOWS.md).
- **macOS** (in Terminal, in this folder): `bash install-macos.sh`. See [MACOS.md](MACOS.md).

Then run it as `hot-cross-words`, or `hot-cross-words PUZZLE.json` to open a puzzle.

If something doesn't work, please write to zklaastest-testing@yahoo.com.
