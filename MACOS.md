# Hot Cross Words on macOS

## What you need

- **Python 3.10 or newer**, from [python.org](https://www.python.org/downloads/macos/) or Homebrew
  (`brew install python@3.13`).
- **This Hot Cross Words folder**, copied anywhere you like, for example `Documents/HotCrossWords-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

That is enough to build puzzles and save JSON and PDF files (the dictionary's word lists are a
separate download, below). Claude's word and clue suggestions also need:

- **Docker Desktop** (Claude runs inside a locked-down Docker container): from
  [docker.com](https://docs.docker.com/desktop/setup/install/mac-install/) or Homebrew
  (`brew install --cask docker`). Open it once after installing, so it can finish setting up.
- **A Claude account** (Pro, Max, Team or Enterprise).

## Install

In **Terminal**, go to the Hot Cross Words folder and run:

```
bash install-macos.sh
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside Hot Cross Words,
adds a `hot-cross-words` command in `~/.local/bin`, installs `claude-hot-cross-words-docker` (the
container Claude runs in) beside it, and puts **Hot Cross Words** in `~/Applications`, so it opens
from Launchpad, Spotlight or the Dock.

## First start

Open Hot Cross Words from Launchpad, or type `hot-cross-words` in Terminal.

- **The dictionary:** Hot Cross Words does not include word lists. **Dictionary ▸ Where to get word
  lists…** gives the two download links (American and British English, from SCOWL, which has its own
  licence): each opens as plain text in your browser; save it into Hot Cross Words' `words` folder
  (the window's **Open the words folder** button) as `american-english.txt` and `british-english.txt`,
  then press **Check again**. Until then, puzzles, clues, Claude and PDFs all work; only the dictionary
  suggestions are missing. **Dictionary ▸ Add a word list file…** adds any text file with one word a line,
  for example macOS's own `/usr/share/dict/words`.
- **Signing in to Claude:** **Claude ▸ Sign in…** shows a sign-in link and a box for the code the page
  gives you, the same three steps as on Linux. The sign-in is saved for Hot Cross Words only.
- **Docker Desktop** has to be running for a Claude suggestion; Hot Cross Words starts it if it isn't.
  The first suggestion builds Claude's container, which takes about 5 minutes.
- **Where things are kept:** puzzles in `~/Documents/HotCrossWords` (unless you save them elsewhere),
  settings and Claude's requests in `~/Library/Application Support/HotCrossWords`, the container's
  sign-in and settings in `~/Library/Application Support/claude-hot-cross-words-docker`.
- **First launch warning:** if macOS says the app can't be checked, right-click Hot Cross Words in
  Applications and choose **Open**.

## From the command line

```
hot-cross-words                  a new puzzle
hot-cross-words puzzle.json      open a puzzle
hot-cross-words --check          run the built-in checks (no Docker or Claude needed)
claude-hot-cross-words-docker --selftest
                                 check the container's protections one by one (needs Docker Desktop)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
