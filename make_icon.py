"""Draw icons/hot-cross-words*.png (+ .ico for Windows, .icns for macOS): a hot cross bun whose cross is crossword squares
(CROSS across, SCONE down)."""
import os
import sys

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QRadialGradient

app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
HERE = os.path.dirname(os.path.abspath(__file__))
S = 512


def draw():
    img = QImage(S, S, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # shadow and bun
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 50))
    p.drawEllipse(QRectF(48, 92, 424, 392))
    g = QRadialGradient(QPointF(210, 170), 330)
    g.setColorAt(0, QColor("#f2b968"))
    g.setColorAt(0.55, QColor("#c9782f"))
    g.setColorAt(1, QColor("#8a4a1c"))
    p.setBrush(g)
    p.drawEllipse(QRectF(36, 60, 440, 400))
    # glaze highlight
    p.setBrush(QColor(255, 255, 255, 55))
    p.drawEllipse(QRectF(110, 100, 150, 70))
    # the cross: 5 squares across, 5 down, sharing the middle one
    cs, cx, cy = 74, 256, 262
    cells = [(0, k) for k in range(-2, 3)] + [(k, 0) for k in range(-2, 3) if k]
    p.setPen(QPen(QColor("#3b2412"), 7))
    p.setBrush(QColor("#fff8e8"))
    for r, c in cells:
        p.drawRect(QRectF(cx + c * cs - cs / 2, cy + r * cs - cs / 2, cs, cs))
    f = QFont("DejaVu Sans", 30, QFont.Weight.Bold)
    p.setFont(f)
    p.setPen(QColor("#3b2412"))
    for (r, c), ch in zip([(0, -2), (0, -1), (0, 0), (0, 1), (0, 2)], "CROSS"):
        p.drawText(QRectF(cx + c * cs - cs / 2, cy + r * cs - cs / 2 + 4, cs, cs), Qt.AlignmentFlag.AlignCenter, ch)
    for (r, c), ch in zip([(-2, 0), (-1, 0), (1, 0), (2, 0)], "SCNE"):     # SCONE down
        p.drawText(QRectF(cx + c * cs - cs / 2, cy + r * cs - cs / 2 + 4, cs, cs), Qt.AlignmentFlag.AlignCenter, ch)
    # clue numbers
    p.setFont(QFont("DejaVu Sans", 13, QFont.Weight.Bold))
    p.drawText(QPointF(cx - 2 * cs - cs / 2 + 8, cy - cs / 2 + 18), "2")
    p.drawText(QPointF(cx - cs / 2 + 8, cy - 2 * cs - cs / 2 + 18), "1")
    p.end()
    return img


img = draw()
os.makedirs(os.path.join(HERE, "icons"), exist_ok=True)
img.save(os.path.join(HERE, "icons", "hot-cross-words.png"))
for s in (16, 24, 32, 48, 64, 128, 256, 512):
    img.scaled(s, s, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(
        os.path.join(HERE, "icons", f"hot-cross-words-{s}.png"))
# Windows (.ico, the Start-menu shortcut) and macOS (.icns, the app bundle), with Pillow
try:
    from PIL import Image
    big = Image.open(os.path.join(HERE, "icons", "hot-cross-words-512.png")).convert("RGBA")
    big.save(os.path.join(HERE, "icons", "hot-cross-words.ico"),
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.save(os.path.join(HERE, "icons", "hot-cross-words.icns"))
except ImportError:
    print("(Pillow not installed: no .ico/.icns)")
print("icons written")
