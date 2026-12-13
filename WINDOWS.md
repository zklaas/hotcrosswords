# Hot Cross Words on Windows

## What you need

- **Python 3.10 or newer.** If you don't have it, type this in **PowerShell**:
  `winget install --id Python.Python.3.13 -e --scope user`
- **This Hot Cross Words folder**, copied anywhere you like, for example `Documents\HotCrossWords-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

That is enough to build puzzles and save JSON and PDF files (the dictionary's word lists are a
separate download, below). Claude's word and clue suggestions also need:

- **Docker Desktop** (Claude runs inside a locked-down Docker container). In **PowerShell**:
  `winget install --id Docker.DockerDesktop -e`, or download it from
  [docker.com](https://docs.docker.com/desktop/setup/install/windows-install/).
- **WSL2** (the Windows Subsystem for Linux, version 2). **Docker Desktop on Windows depends on it**:
  Docker's containers run inside WSL2. Docker Desktop's installer sets it up; if it doesn't, type
  `wsl --install` in PowerShell and restart Windows. WSL2 needs Windows 10 (version 22H2) or Windows 11,
  with virtualization switched on.
- **A Claude account** (Pro, Max, Team or Enterprise).

## Install

In **PowerShell**, go to the Hot Cross Words folder and run:

```
powershell -ExecutionPolicy Bypass -File install.ps1
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside Hot Cross Words,
adds a `hot-cross-words` command, installs `claude-hot-cross-words-docker` (the container Claude runs
in), and puts **Hot Cross Words** in the Start menu. At the end it says whether Docker Desktop and
WSL2 are still missing.

## First start

Open Hot Cross Words from the Start menu, or type `hot-cross-words` in a **new** PowerShell or Command
Prompt window.

- **The dictionary:** Hot Cross Words does not include word lists. **Dictionary ▸ Where to get word
  lists…** gives the two download links (American and British English, from SCOWL, which has its own
  licence): each opens as plain text in your browser; save it into Hot Cross Words' `words` folder
  (the window's **Open the words folder** button) as `american-english.txt` and `british-english.txt`,
  then press **Check again**. Until then, puzzles, clues, Claude and PDFs all work; only the dictionary
  suggestions are missing. **Dictionary ▸ Add a word list file…** adds any text file with one word a line.
- **Signing in to Claude:** **Claude ▸ Sign in…** opens a Claude window. In it, press Enter to choose
  your Claude account, open the link it shows in your browser, approve, paste the code the page gives
  you back into the Claude window, press Enter, then type `/exit` and press Enter. The sign-in is
  saved for Hot Cross Words only.
- **Docker Desktop** has to be running for a Claude suggestion; Hot Cross Words starts it if it isn't.
  The first suggestion builds Claude's container, which takes about 5 minutes.
- **Where things are kept:** puzzles in `Documents\HotCrossWords` (unless you save them elsewhere),
  settings in `%APPDATA%\HotCrossWords`, Claude's requests in `%LOCALAPPDATA%\HotCrossWords`, the
  container's sign-in and settings in `%APPDATA%\claude-hot-cross-words-docker` and
  `%LOCALAPPDATA%\claude-hot-cross-words-docker`.
- If Docker Desktop reports a WSL problem, type `wsl --update` in PowerShell and start it again.

## From the command line

```
hot-cross-words                  a new puzzle
hot-cross-words puzzle.json      open a puzzle
hot-cross-words --check          run the built-in checks (no Docker or Claude needed)
claude-hot-cross-words-docker --selftest
                                 check the container's protections one by one (needs Docker Desktop)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
