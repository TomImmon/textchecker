"""Erzeugt textchecker/assets/textchecker.ico (Lupe über Textzeilen). Einmalig ausführen."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QPainter, QPen

OUT = Path(__file__).resolve().parents[1] / "textchecker" / "assets"


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64
    # Blatt
    p.setPen(QPen(QColor("#2b579a"), 2 * s))
    p.setBrush(QBrush(QColor("#ffffff")))
    p.drawRoundedRect(QRectF(6 * s, 4 * s, 40 * s, 52 * s), 4 * s, 4 * s)
    # Textzeilen
    p.setPen(QPen(QColor("#2b579a"), 3 * s, Qt.SolidLine, Qt.RoundCap))
    for i, w in enumerate((28, 24, 28, 18)):
        y = (14 + i * 9) * s
        p.drawLine(QPointF(12 * s, y), QPointF((12 + w) * s, y))
    # Lupe
    p.setPen(QPen(QColor("#c00000"), 5 * s, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(QBrush(QColor(255, 255, 255, 170)))
    p.drawEllipse(QPointF(40 * s, 38 * s), 12 * s, 12 * s)
    p.drawLine(QPointF(49 * s, 47 * s), QPointF(59 * s, 57 * s))
    p.end()
    return img


def main() -> int:
    QGuiApplication(sys.argv[:1])
    OUT.mkdir(parents=True, exist_ok=True)
    draw(256).save(str(OUT / "textchecker.ico"))
    draw(256).save(str(OUT / "textchecker.png"))
    print(OUT / "textchecker.ico")
    return 0


if __name__ == "__main__":
    sys.exit(main())
