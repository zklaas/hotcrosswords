#!/usr/bin/env bash
# Install the `hot-cross-words` command, icon and desktop menu entry for this user,
# and Hot Cross Words' own Claude container launcher (claude-hot-cross-words-docker).
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
mkdir -p ~/.local/bin ~/.local/share/applications
chmod +x "$HERE/run.sh"
ln -sf "$HERE/run.sh" ~/.local/bin/hot-cross-words
for s in 16 24 32 48 64 128 256 512; do
  d=~/.local/share/icons/hicolor/${s}x${s}/apps; mkdir -p "$d"
  cp "$HERE/icons/hot-cross-words-$s.png" "$d/hot-cross-words.png"
done
cat > ~/.local/share/applications/hot-cross-words.desktop <<DESK
[Desktop Entry]
Type=Application
Version=1.0
Name=Hot Cross Words
GenericName=Crossword Puzzle Creator
Comment=Make crossword puzzles with dictionary and Claude suggestions; save as JSON or PDF
Keywords=crossword;puzzle;words;clues;dictionary;claude;
Exec=$HOME/.local/bin/hot-cross-words %f
Icon=hot-cross-words
Terminal=false
Categories=Game;LogicGame;Education;
StartupNotify=true
StartupWMClass=hot-cross-words
DESK
gtk-update-icon-cache -q ~/.local/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q ~/.local/share/applications 2>/dev/null || true
bash "$HERE/claude-hot-cross-words-docker/install.sh" || echo "(Claude suggestions not set up: see above)"
echo "Installed: run 'hot-cross-words'"
