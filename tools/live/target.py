"""Test window for the live replay check: 12 numbered buttons, each a different colour and shape,
so every crop the recorder takes is unique. Every click is appended to a log file as one JSON line.

    python tools/live/target.py LOG [--offset PX]

--offset moves the grid inside the window, so replay has to find the buttons by picture,
not by where they were when recorded. Nothing here types or reads keys."""
import argparse
import json
import sys
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

COLOURS = ["#C0392B", "#2E7638", "#1F5FA8", "#B9770E", "#7D3C98", "#117A65",
           "#A04000", "#2C3E50", "#B03A6B", "#4D7C0F", "#6C3483", "#0E6655"]
SHAPES = ["●", "■", "▲", "◆", "★", "✚", "⬟", "⬢", "♥", "♣", "♠", "☀"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--offset", type=int, default=0)
    a = ap.parse_args()
    app = QApplication(sys.argv)
    app.setDesktopFileName("jander-live-target")
    w = QWidget(); w.setWindowTitle("jander live check: click targets")
    w.setStyleSheet("background:#F4F2EC")
    outer = QVBoxLayout(w); outer.setContentsMargins(24 + a.offset, 24 + a.offset, 24, 24)
    outer.addWidget(QLabel("jander live check. Click the buttons the terminal asks for."))
    grid = QGridLayout(); grid.setSpacing(18); outer.addLayout(grid); outer.addStretch(1)

    def clicked(n: int):
        with open(a.log, "a") as f:
            f.write(json.dumps({"button": n, "at": time.time()}) + "\n")

    for i in range(12):
        b = QPushButton(f"{SHAPES[i]}  {i + 1}")
        b.setFixedSize(132, 84)
        b.setStyleSheet(f"QPushButton{{background:{COLOURS[i]};color:white;font-size:26px;font-weight:700;"
                        f"border-radius:{6 + 5 * (i % 4)}px;border:3px solid #10151B}}")
        b.clicked.connect(lambda _=False, n=i + 1: clicked(n))
        grid.addWidget(b, i // 4, i % 4)
    w.resize(680 + a.offset, 420 + a.offset)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
