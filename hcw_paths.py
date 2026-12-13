"""Where Hot Cross Words keeps its files on each system.

Linux:   ~/.config/hot-cross-words (settings)   ~/.local/share/hot-cross-words (Claude requests)
Windows: %APPDATA%\\HotCrossWords                %LOCALAPPDATA%\\HotCrossWords
macOS:   ~/Library/Application Support/HotCrossWords (both)
Puzzles: ~/Documents/HotCrossWords everywhere.

HOT_CROSS_WORDS_CONFIG, HOT_CROSS_WORDS_DATA and HOT_CROSS_WORDS_DOCS override them
(the checks use throwaway folders).
"""
import os
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"
HOME = Path.home()


def _folders():
    if WINDOWS:
        roaming = Path(os.environ.get("APPDATA") or HOME / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or HOME / "AppData" / "Local")
        config, data = roaming / "HotCrossWords", local / "HotCrossWords"
    elif MACOS:
        config = data = HOME / "Library" / "Application Support" / "HotCrossWords"
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "hot-cross-words"
        data = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local" / "share") / "hot-cross-words"
    return (Path(os.environ.get("HOT_CROSS_WORDS_CONFIG") or config),
            Path(os.environ.get("HOT_CROSS_WORDS_DATA") or data),
            Path(os.environ.get("HOT_CROSS_WORDS_DOCS") or HOME / "Documents" / "HotCrossWords"))


CONFIG_DIR, DATA_DIR, DOCS_DIR = _folders()

# Fonts, best first: DejaVu on Linux, then what Windows and macOS have.
SANS = ["DejaVu Sans", "Segoe UI", "Arial", "Helvetica Neue", "Helvetica"]
SERIF = ["DejaVu Serif", "Georgia", "Times New Roman", "Times"]
MONO = ["DejaVu Sans Mono", "Consolas", "Menlo", "Courier New"]


def font(families, size=None, bold=False):
    """A QFont trying each family in turn (Qt picks the first one installed)."""
    from PyQt6.QtGui import QFont
    f = QFont()
    f.setFamilies(families)
    if families is MONO:
        f.setStyleHint(QFont.StyleHint.Monospace)
    if size is not None:
        f.setPointSizeF(size)
    f.setBold(bold)
    return f
