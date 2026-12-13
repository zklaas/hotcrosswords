# Third-party sources

HotCrossWords uses these open-source sources, each under its own licence.

| Source | Licence | Note |
|---|---|---|
| Python package PIL | MIT-CMU | Pillow is imported, not copied, and only by make_icon.py, which uses it to write the .ico/.icns files. THIRD-PARTY.md names its HPND-style licence, which Pillow declares as MIT-CMU. |
| Python package PyQt6 | GPL-3.0-only | PyQt6 is imported and installed separately, not bundled (THIRD-PARTY.md). Its open-source edition is GPL v3. |
