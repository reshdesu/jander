"""The jander window: sidebar (Scripts, Desktops) and the Desktops page, built to the approved
boards Desktops, DesktopFocus and DesktopsSetup (design/mockups/gen_desktops.py, 2026-12-10).

Object names are the boards' data-ui names (tests/test_no_extras.py). Previews come from the
service as small JPEGs on a worker thread: tiles at 2 frames a second, the open desktop at full
rate, nothing while the window is hidden. While the person has taken over a desktop, their mouse
and keys over the live view go to it; Ctrl+Alt lets go.
"""

from __future__ import annotations

import base64
import re as _re
import sys
import threading
import time
from pathlib import Path

from .drawing import OWL_BODY, OWL_CUTS, colours, owl_svg, tray_icon_path

GREEN = "#468C4E"
WIN_W, WIN_H = 1280, 800
TILE_FPS, FOCUS_FPS = 2, 60
OWL_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="{s}" height="{s}" viewBox="0 0 16 16"><mask id="m" '
           'maskUnits="userSpaceOnUse" x="0" y="0" width="16" height="16"><g transform="translate(8 8) scale(0.1475) '
           'translate(-63.75 -63.5)"><path d="{body}" fill="white" stroke="white" stroke-width="2.5" stroke-linejoin="round"/>'
           '{cuts}</g></mask><rect width="16" height="16" fill="{c}" mask="url(#m)"/></svg>')


def _ico(path: str, size: int = 16, sw: float = 1.6) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 16 16" fill="none" '
            f'stroke="currentColor" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">{path}</svg>')


# the boards' icons (gen_desktops.py)
I_PAUSE = _ico('<path d="M5.5 3.5v9M10.5 3.5v9"/>', 16, 2)
I_PLAY = _ico('<path d="M5.6 3.4v9.2c0 .5.5.8.9.5l6.3-4.6a.6.6 0 0 0 0-1L6.5 2.9c-.4-.3-.9 0-.9.5z" fill="currentColor" stroke="none"/>')  # centroid on the centre (optical)
I_STOP = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect x="3" y="3" width="10" height="10" rx="2" fill="currentColor"/></svg>'
I_OPEN = _ico('<path d="M9.5 2.5h4v4"/><path d="M13.5 2.5 9 7"/><path d="M6.5 13.5h-4v-4"/><path d="M2.5 13.5 7 9"/>')
I_CLOSE = _ico('<path d="m4 4 8 8M12 4l-8 8"/>', 14, 1.7)
I_PLUS = _ico('<path d="M8 3v10M3 8h10"/>', 16, 1.8)
I_BACK = _ico('<path d="M10 3.5 5.5 8l4.5 4.5"/>', 16, 1.8)
I_SCRIPTS = _ico('<path d="M5 4h8M5 8h8M5 12h8"/><path d="M2.5 4h.1M2.5 8h.1M2.5 12h.1"/>')
I_DESKTOPS = _ico('<rect x="1.5" y="2.5" width="5.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="5.5" height="4.5" rx="1"/>'
                  '<rect x="1.5" y="9" width="5.5" height="4.5" rx="1"/><rect x="9" y="9" width="5.5" height="4.5" rx="1"/>')
I_HAND = _ico('<g transform="translate(0.4 0.4)"><path d="M5.5 8V3.8a1 1 0 0 1 2 0V7.5M7.5 7V2.8a1 1 0 0 1 2 0V7.5M9.5 7.2V3.8a1 1 0 0 1 2 0v5.4c0 2.6-1.8 '
              '4.6-4.3 4.6-1.6 0-2.6-.7-3.5-2L2.3 9.4a1 1 0 0 1 1.6-1.2L5.5 9.8"/></g>')
I_COPY = _ico('<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/><path d="M10.5 5.5v-2a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2"/>', 14)
I_RETRY = _ico('<path d="M13 8a5 5 0 1 1-1.5-3.5"/><path d="M13 2.5v3h-3"/>', 14)
I_POWER = _ico('<path d="M8 2v5.5"/><path d="M4.6 4.2a5 5 0 1 0 6.8 0"/>')
I_EXT = _ico('<path d="M9 3h4v4"/><path d="M13 3 7.5 8.5"/><path d="M11 9.5V13H3V5h3.5"/>')
I_MEM = _ico('<rect x="3" y="3" width="10" height="10" rx="1.5"/><path d="M6 1.5v1.5M10 1.5v1.5M6 13v1.5M10 13v1.5M1.5 6h1.5'
             'M1.5 10h1.5M13 6h1.5M13 10h1.5"/>', 12)
I_MONITOR = _ico('<rect x="1.5" y="2.5" width="13" height="8.5" rx="1"/><path d="M5.5 14h5M8 11v3"/>', 14)
I_X = _ico("<path d='m5 5 6 6M11 5l-6 6'/>", 12, 1.8)
# Scripts and Failure pages (gen_window_pages.py)
I_TRASH = _ico('<path d="M2.5 4.5h11"/><path d="M6 4.5V3h4v1.5"/><path d="M4 4.5l.7 9h6.6l.7-9"/><path d="M6.7 7v4.5M9.3 7v4.5"/>')
I_TEXT = _ico('<path d="M4 2.5h5.5L12 5v8.5H4z"/><path d="M9.5 2.5V5H12"/><path d="M6 8h4M6 10.5h4"/>')
I_NEXT = _ico('<path d="m6 3.5 4.5 4.5L6 12.5"/>', 16, 1.8)
I_CLOCK = _ico('<circle cx="8" cy="8" r="5.5"/><path d="M8 5v3l2 1.5"/>', 12)
I_PICK = _ico('<path d="M3 3h4M3 3v4M13 3H9M13 3v4M3 13h4M3 13V9M13 13H9M13 13V9"/>', 14)
I_TEXTFIND = _ico('<path d="M3 4V3h7v1M6.5 3v8"/><circle cx="11" cy="11" r="2.2"/><path d="m12.6 12.6 1.6 1.6"/>', 14)
I_LOOSE = _ico('<path d="M2.5 8h11"/><circle cx="6" cy="8" r="1.8" fill="currentColor"/><path d="M2.5 12h11"/>'
               '<circle cx="10" cy="12" r="1.8" fill="currentColor"/><path d="M2.5 4h11"/><circle cx="8" cy="4" r="1.8" fill="currentColor"/>', 14)
I_SKIP = _ico('<path d="M3 8h7"/><path d="m8 5 3 3-3 3"/><path d="M13 3.5v9"/>', 14)
I_INFO = _ico('<circle cx="8" cy="8" r="6"/><path d="M8 7.2v3.6"/><path d="M8 5.1v.1"/>', 14)
I_WARN = _ico('<path d="M8 2.2 14.2 13H1.8z"/><path d="M8 6.5v3"/><path d="M8 11.2v.1"/>', 14)


def rec_svg(ink: str, dot: str) -> str:
    """Record: viewfinder corners around a red dot (PanelModern board)."""
    from .drawing import REC_FRAME
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 11 11"><path '
            f'd="{REC_FRAME}" fill="none" stroke="{ink}" stroke-width="1.2" stroke-linecap="round" '
            f'stroke-linejoin="round"/><circle cx="5.5" cy="5.5" r="2.4" fill="{dot}"/></svg>')

WORD = {"starting": "Running", "running": "Running", "paused": "Paused", "done": "Done", "error": "Needs a look"}
OWL_KEY = {"starting": "running", "running": "running", "paused": "paused", "done": "done", "error": "error"}


# Windows extended scan codes -> evdev (take over a Windows Sandbox desktop)
WIN_EXTENDED = {0x1C: 28, 0x1D: 97, 0x38: 100, 0x47: 102, 0x48: 103, 0x49: 104, 0x4B: 105, 0x4D: 106, 0x4F: 107,
                0x50: 108, 0x51: 109, 0x52: 110, 0x53: 111, 0x5B: 125, 0x5C: 126, 0x5D: 127}


def tile_text(d: dict) -> tuple[str, str]:
    """(word, detail) under a tile, as the board writes them."""
    st = d["state"]
    if st == "starting" and d.get("sandbox"):
        return "Starting", "Windows Sandbox, about 50 s"
    if st == "error":
        return WORD[st], (f"{d['label']} didn't start" if d.get("failed_start") else d.get("error") or "")
    if st == "done":
        secs = round((d.get("finished") or time.time()) - d["started"])
        return WORD[st], f"{d['steps']} steps in {secs} s"
    if st == "paused":
        if d.get("taken"):
            return WORD[st], "you're in control of this desktop"
        return WORD[st], f"Paused by you at step {max(d['step'], 1)} of {d['steps']}"
    step = max(d["step"], 1)
    return WORD[st], f"Step {step} of {d['steps']}" + (f" · {d['doing']}" if d.get("doing") else "")


def summary_parts(ds: list[dict]) -> list[tuple[str, str]]:
    """The page's summary line: (owl key, words), e.g. ("running", "3 running")."""
    n = {"running": 0, "paused": 0, "error": 0, "done": 0, "starting": 0}
    for d in ds:
        n["starting" if d["state"] == "starting" and d.get("sandbox") else OWL_KEY[d["state"]]] += 1
    out = []
    if n["starting"]:
        out.append(("running", f"{n['starting']} starting"))
    for key, words in (("running", "running"), ("error", "needs a look")):
        if n[key]:
            out.append((key, f"{n[key]} {words}"))
    return out


def memory_words(mb: float) -> str:
    return f"about {mb / 1024:.1f} GB" if mb >= 1000 else f"about {round(mb)} MB"


def build_window(theme: str, stop_key: str, call, scripts: "callable", frames_client=None, record=None):
    """``call(method, **kw)`` talks to the service; ``scripts()`` lists scripts (name, path);
    ``frames_client()`` makes a separate service client for the preview thread; ``record()`` starts
    a recording (the edge panel is the Recorder)."""
    from PySide6.QtCore import QByteArray, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
    from PySide6.QtGui import (QColor, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen,
                               QPixmap)
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtSvgWidgets import QSvgWidget
    from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                                   QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

    c = colours(theme)
    hc = theme.endswith("-hc")
    panel_kind = "light" if theme.startswith("light") else "dark"
    gnome = not sys.platform.startswith("win")
    win_border = c["border_strong"] if hc else c["border"]

    def svg_icon(svg: str, colour: str, w: int, h: int) -> QIcon:
        pm = QPixmap(w * 2, h * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        QSvgRenderer(QByteArray(svg.replace("currentColor", colour).encode())).render(p)
        p.end()
        pm.setDevicePixelRatio(2)
        return QIcon(pm)

    def owl(size: int, colour: str = GREEN, name: str = "_owl") -> QSvgWidget:
        w = QSvgWidget()
        w.load(QByteArray(owl_svg(size, colour).encode()))
        w.setFixedSize(size, size)
        w.setObjectName(name)
        return w

    def owl_state(key: str) -> QSvgWidget:
        w = QSvgWidget(str(tray_icon_path(key, 16, panel_kind)))
        w.setFixedSize(16, 16)
        w.setObjectName("_owl-state")
        return w

    def label(text: str, style: str = "", name: str = "_") -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        lab.setIndent(0)              # no extra indent beside a stylesheet padding (Qt adds ~half an x otherwise)
        if style:
            lab.setStyleSheet(style)
            m = _re.search(r"font-size:(\d+)px", style)
            if m:                     # one line at the boards' line height (1.45), as the panel's labels
                lab.ensurePolished()    # never below what its padding needs
                lab.setMinimumHeight(max(lab.minimumSizeHint().height(), round(int(m.group(1)) * 1.45)))
        return lab

    class Para(QLabel):
        """Wrapped text at the boards' line height (1.45 x the font size; Qt's own is tighter)."""
        def __init__(self, style: str):
            super().__init__()
            self.setObjectName("_")
            self.setStyleSheet(style)
            self.lh = round(int(_re.search(r"font-size:(\d+)px", style).group(1)) * 1.45)
            self.setTextFormat(Qt.RichText); self.setWordWrap(True)

        def setText(self, text: str):
            super().setText(f'<div style="line-height:{self.lh}px">{text}</div>' if text else "")

    def num(lab: QLabel) -> QLabel:
        """Tabular figures, where the boards mark text as numbers (.num)."""
        f = lab.font(); f.setFeature(QFont.Tag("tnum"), 1); lab.setFont(f)
        return lab

    def para(text: str, style: str) -> QLabel:
        p = Para(style); p.setText(text)
        return p

    def icon_button(svg: str, name: str, colour: str | None = None, size: int = 16) -> QPushButton:
        b = QPushButton()
        b.setObjectName("_icon")
        b.setProperty("kind", "icon")
        b.setFixedSize(32, 32)
        b.setIcon(svg_icon(svg, colour or c["text_2"], size, size))
        b.setIconSize(QSize(size, size))
        b.setAccessibleName(name)
        b.setCursor(Qt.PointingHandCursor)
        return b

    def button(text: str, svg: str = "", kind: str = "plain", name: str = "_btn") -> QPushButton:
        b = QPushButton(("  " if svg and text else "") + text)          # Qt's icon gap is 4 px; the boards' is 8
        b.setObjectName(name)
        b.setProperty("kind", kind)
        ink = {"primary": c["on_accent"], "plain": c["text"], "danger": c["error_text"], "quiet": c["accent"]}[kind]
        if svg == I_STOP and text:                                       # the boards draw a plain 10 px square
            b.setIcon(svg_icon('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" '
                               'rx="2" fill="currentColor"/></svg>', ink, 10, 10))
            b.setIconSize(QSize(10, 10))
        elif svg:
            b.setIcon(svg_icon(svg, ink, 16, 16))
            b.setIconSize(QSize(14, 14))
        b.setFixedHeight(36)
        b.setCursor(Qt.PointingHandCursor)
        return b

    class ButtonGroup(QFrame):
        """Joined icon buttons (the boards' role=group): one outline, a 1 px line between the
        visible segments, and the end segments take the outline's rounded corners."""
        LINE = c["border_strong"] if hc else "rgba(128,128,128,0.38)"   # high contrast: border-strong (board CSS)

        def __init__(self, name: str = "_group"):
            super().__init__()
            self.setObjectName(name)
            self.segs: list = []
            self.setFixedHeight(36)
            self.box = QHBoxLayout(self); self.box.setContentsMargins(0, 0, 0, 0); self.box.setSpacing(1)  # segments sit on the outline, as on the boards
            self.setStyleSheet(f"#{name}{{border:0;background:transparent}}")   # the outline is painted, under the segments

        def add(self, b):
            self.segs.append(b); self.box.addWidget(b); b.installEventFilter(self); self._restyle()
            return b

        def eventFilter(self, obj, ev):
            from PySide6.QtCore import QEvent
            if ev.type() in (QEvent.Show, QEvent.Hide):
                self._restyle()
            return False

        def _restyle(self):
            vis = [b for b in self.segs if not b.isHidden()]
            for b in self.segs:
                i = vis.index(b) if b in vis else -1
                r = ("8px" if len(vis) == 1 else "8px 0 0 8px" if i == 0 else "0 8px 8px 0" if i == len(vis) - 1 else "0")
                tl, tr, br, bl = (r.split() + [r] * 4)[:4] if " " in r else (r,) * 4
                bg = c["accent"] if b.property("filled") else "transparent"
                hov = c["accent"] if b.property("filled") else c["surface_2"]
                b.setStyleSheet(f"QPushButton{{border:0;background:{bg};border-top-left-radius:{tl};border-top-right-radius:{tr};"
                                f"border-bottom-right-radius:{br};border-bottom-left-radius:{bl}}}"
                                f"QPushButton:hover{{background:{hov}}}")
            self.update()

        def paintEvent(self, e):
            super().paintEvent(e)
            from PySide6.QtGui import QColor, QPainter
            from PySide6.QtCore import QRectF
            p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(QColor(c["border_strong"]) if hc else QColor(128, 128, 128, 97))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
            p.setRenderHint(QPainter.Antialiasing, False)
            vis = [b for b in self.segs if not b.isHidden()]
            for b in vis[1:]:
                x = b.geometry().left() - 1
                p.drawLine(x, 0, x, self.height() - 1)

    def seg(svg: str, tip: str, name: str, filled: bool = False, colour: str | None = None, size: int = 36) -> QPushButton:
        """One icon segment of a ButtonGroup, or a lone outlined icon button; its tooltip is its name."""
        b = QPushButton(); b.setObjectName(name); b.setProperty("kind", "seg"); b.setProperty("filled", filled)
        b.setFixedSize(size, size)
        b.setIcon(svg_icon(svg, c["on_accent"] if filled else (colour or c["text"]), 16, 16)); b.setIconSize(QSize(16, 16))
        b.setAccessibleName(tip); b.setToolTip(tip); b.setCursor(Qt.PointingHandCursor)
        return b

    def lone(svg: str, tip: str, name: str, colour: str | None = None) -> QPushButton:
        """A single outlined icon button (the boards' Delete, New desktop, Check again)."""
        b = seg(svg, tip, name, colour=colour)
        b.setStyleSheet(f"QPushButton{{border:1px solid {ButtonGroup.LINE};border-radius:8px;background:transparent}}"
                        f"QPushButton:hover{{background:{c['surface_2']}}}")
        return b

    def clear(box) -> None:
        """Empty a layout now (deleteLater alone leaves the old widgets drawn until the next loop)."""
        while box.count():
            it = box.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide(); w.deleteLater()

    def icon_label(svg: str, colour: str, size: int) -> QLabel:
        lab = QLabel(); lab.setObjectName("_i")
        lab.setPixmap(svg_icon(svg, colour, size, size).pixmap(size, size)); lab.setFixedSize(size, size)
        return lab

    def kbd(key: str) -> QLabel:
        k = label(key, f"font-family:'JetBrains Mono',monospace;font-size:11px;font-weight:500;color:{c['text_2']};"
                       f"background:{c['surface_2']};border:1px solid {c['border']};"
                       f"border-radius:4px;padding:0 4px")
        k.ensurePolished()
        k.setFixedSize(k.fontMetrics().horizontalAdvance(key) + 12, 20)   # 4 px padding, 1 px border, 1 px spare
        k.setAlignment(Qt.AlignCenter)
        return k

    class StatusLine(QWidget):
        """"<b>Word</b> · detail · See why ›" under a name: real widgets, so the 600 weight is real
        (Qt rich text can't set the variable font's weight)."""
        def __init__(self, on_see=None, indent: int = 0):
            super().__init__()
            self.setObjectName("_status")
            h = QHBoxLayout(self); h.setContentsMargins(indent, 0, 0, 0); h.setSpacing(0)
            self.word = label("", "font-size:12px;font-weight:600")
            self.detail = label("", f"font-size:12px;color:{c['text_2']}"); self.detail.setMinimumWidth(1)
            self.see = QPushButton("See why ›"); self.see.setObjectName("_see"); self.see.setCursor(Qt.PointingHandCursor)
            self.see.setFlat(True)
            if on_see is not None:
                self.see.clicked.connect(on_see)
            self.dot = label(" · ", f"font-size:12px;color:{c['text_2']}")
            for w in (self.word, self.detail, self.dot, self.see):
                h.addWidget(w)
            h.addStretch(1)
            self._t = ""

        def set(self, word: str, colour: str, detail: str, see: bool = False):
            t = (word, colour, detail, see)
            if t == self._t:
                return
            self._t = t
            self.word.setVisible(bool(word))
            self.word.setText(word)
            self.word.setStyleSheet(f"font-size:12px;font-weight:600;color:{colour}")
            self.detail.setText((" · " if word else "") + detail)
            self.dot.setVisible(see); self.see.setVisible(see)

        def text(self) -> str:
            word, _, detail, see = self._t or ("", "", "", False)
            return (f"{word} · " if word else "") + detail + (" · See why ›" if see else "")

    # the select's chevron (QSS takes an image file, not inline SVG)
    import tempfile
    chevron = Path(tempfile.gettempdir()) / f"jander-chevron-{c['text'].lstrip('#')}.svg"
    if not chevron.exists():
        chevron.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6"><path d="M1 1 L5 5 L9 1" '
                           f'fill="none" stroke="{c["text"]}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
                           encoding="utf-8")
    chevron = chevron.as_posix()
    qss = f"""
    QWidget {{ color:{c['text']}; font-size:14px; }}
    QLabel {{ background:transparent; }}
    #_side {{ background:{c['surface']}; border-right:1px solid {c['border'] if gnome else 'transparent'}; }}
    #_main {{ background:{c['bg']}; }}
    #_main[os="windows"] {{ border-top:1px solid {c['border']}; border-left:1px solid {c['border']}; border-top-left-radius:8px; }}
    #_nav {{ border:none; border-radius:6px; text-align:left; padding:0 10px; height:36px; background:transparent; }}
    #_nav:hover {{ background:{c['surface_2']}; }}
    #_nav[on="true"] {{ background:{c['surface_2']}; font-weight:600; }}
    #window-stop-key {{ border-top:1px solid {c['border']}; }}
    QPushButton[kind="icon"] {{ border:none; background:transparent; border-radius:6px; }}
    QPushButton[kind="icon"]:hover {{ background:{c['surface_2']}; }}
    QPushButton[kind="primary"], QPushButton[kind="plain"], QPushButton[kind="danger"], QPushButton[kind="quiet"] {{
        border:none; border-radius:6px; padding:0 14px; font-size:14px; font-weight:600; }}
    QPushButton[kind="primary"] {{ background:{c['accent']}; color:{c['on_accent']}; }}
    QPushButton[kind="primary"]:hover {{ background:{c['accent_hover']}; }}
    QPushButton[kind="plain"] {{ background:{c['surface_2']}; color:{c['text']}; }}
    QPushButton[kind="danger"] {{ background:{c['surface_2']}; color:{c['error_text']}; }}
    QPushButton[kind="quiet"] {{ background:transparent; color:{c['accent']}; }}
    QPushButton:focus {{ outline:none; }}
    #_close {{ border:none; border-radius:12px; background:{c['surface_2']}; }}
    #new-desktop-dialog {{ background:{c['surface']}; border:1px solid {win_border}; border-radius:12px; }}
    QComboBox {{ min-height:34px; max-height:34px; border-radius:6px; border:1px solid {c['border_strong']}; background:{c['surface']};
                 color:{c['text']}; font-size:14px; padding:0 10px; }}
    QComboBox::drop-down {{ border:none; width:28px; }}
    QComboBox::down-arrow {{ image:url("{chevron}"); width:10px; height:6px; }}
    #install-command {{ background:{c['surface_2']}; border-radius:6px; }}
    #_see {{ border:none; background:transparent; padding:0; color:{c['warning_text']}; font-size:12px; font-weight:600; }}
    #failure-banner {{ background:{c['warning_soft']}; border-radius:10px; }}
    #sandbox-note {{ background:{c['info_soft']}; border-radius:8px; }}
    QFrame#desktop-error {{ background:{c['warning_soft']}; border-radius:10px; }}
    QPushButton[kind="primary"]:disabled {{ background:{c['surface_2']}; color:{c['text_disabled']}; }}
    #script-row {{ border-radius:8px; background:transparent; }}
    #script-row[sel="true"] {{ background:{c['surface_2']}; }}
    #step-row[failed="true"] {{ background:{c['warning_soft']}; border-radius:8px; }}
    #_fix, #fix-primary {{ text-align:left; border:1px solid {c['border']}; border-radius:8px; background:{c['surface']}; }}
    #_fix[outlined="true"], #fix-primary[outlined="true"] {{ border:2px solid {c['accent']}; }}
    #_noshot {{ background:{c['surface_2']}; border-radius:10px; color:{c['text_2']}; font-size:12px; }}
    """

    # ------------------------------------------------------------------ previews
    class Frames(QObject):
        """Fetches previews on its own thread and service connection (never blocks the window)."""
        got = Signal(int, QImage)

        def __init__(self):
            super().__init__()
            self.want: dict[int, tuple[int, int, float]] = {}    # id -> (w, h, fps)
            self.stop_ev = threading.Event()
            self.t = threading.Thread(target=self.loop, daemon=True, name="jander-previews")
            self.t.start()

        def loop(self):
            client, due = None, {}
            while not self.stop_ev.is_set():
                want = dict(self.want)
                if not want:
                    time.sleep(0.05)
                    continue
                now = time.monotonic()
                did = False
                for id_, (w, h, fps) in want.items():
                    if now < due.get(id_, 0):
                        continue
                    due[id_] = now + 1.0 / fps
                    try:
                        if client is None:
                            client = frames_client() if frames_client else None
                        r = client.call("desktop_frame", id=id_, width=w, height=h, quality=80) if client else None
                    except Exception:  # noqa: BLE001
                        client, r = None, None
                        time.sleep(0.2)
                    if r and r.get("jpeg"):
                        img = QImage.fromData(base64.b64decode(r["jpeg"]), "JPG")
                        self.got.emit(id_, img)
                    did = True
                if not did:
                    time.sleep(0.004)

    # ------------------------------------------------------------------ pieces
    class Screen(QWidget):
        """A desktop's picture with the board's chip (top left) and progress line (bottom)."""
        def __init__(self, chip: str = "", progress: bool = True, radius: int = 10):
            super().__init__()
            self.img: QImage | None = None
            self.chip, self.progress, self.pct, self.radius = chip, progress, 0.0, radius
            self.frame_on = False

        def set_image(self, img: QImage):
            self.img = img
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            r = QRectF(self.rect())
            path = QPainterPath()
            path.addRoundedRect(r, self.radius, self.radius)
            p.setClipPath(path)
            p.fillRect(self.rect(), QColor("#101317"))
            if self.img is not None:
                p.drawImage(r, self.img)
            if self.chip:
                f = p.font(); f.setPixelSize(11); f.setWeight(f.Weight.DemiBold)
                f.setVariableAxis(f.Tag("wght"), 600.0); p.setFont(f)
                tw = p.fontMetrics().horizontalAdvance(self.chip)
                box = QRectF(8, 8, tw + 14, 20)
                p.setPen(Qt.NoPen); p.setBrush(QColor(16, 19, 23, 209))
                p.drawRoundedRect(box, 6, 6)
                p.setPen(QColor("#F2F2F2")); p.drawText(box, Qt.AlignCenter, self.chip)
            if self.progress:
                y = self.height() - 3
                p.fillRect(QRectF(0, y, self.width(), 3), QColor(16, 19, 23, 153))
                p.fillRect(QRectF(0, y, self.width() * self.pct, 3), QColor(c["indicator"]))
            p.setClipping(False)
            if self.frame_on:      # take over: a blue frame says you're in control
                p.setPen(QPen(QColor(c["focus"]), 3)); p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), self.radius, self.radius)

    class LiveView(Screen):
        """The open desktop at full rate; while taken over, the person's mouse and keys go to it."""
        def __init__(self, window):
            super().__init__(progress=False)
            self.setObjectName("live-view")
            self.setAccessibleName("Desktop, live")
            self.setFixedSize(960, 540)
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.StrongFocus)
            self.w = window
            self.dsize = (1920, 1080)
            self.active = False          # taken over, and not let go with Ctrl+Alt
            self.let_go = False
            self.pending: list = []
            self.mods = set()
            self.flush_t = QTimer(self, interval=8, timeout=self.flush)

        def set_active(self, on: bool):
            self.active = on
            self.frame_on = self.w.taken
            if on:
                self.setFocus()
                self.flush_t.start()
            else:
                self.flush_t.stop()
                self.pending.clear()
            self.update()

        def map(self, pos):
            return [round(pos.x() * self.dsize[0] / self.width()), round(pos.y() * self.dsize[1] / self.height())]

        def send(self, ev, now=False):
            if not self.active:
                return
            if ev[0] == "move" and self.pending and self.pending[-1][0] == "move":
                self.pending[-1] = ev             # coalesce moves
            else:
                self.pending.append(ev)
            if now:
                self.flush()

        def flush(self):
            if self.pending and self.w.focused is not None:
                evs, self.pending = self.pending, []
                call("desktop_input", id=self.w.focused, events=evs)

        def mouseMoveEvent(self, e):
            self.send(["move", *self.map(e.position())])

        def mousePressEvent(self, e):
            if self.w.taken and not self.active:
                self.let_go = False
                self.set_active(True)         # click back in after letting go
            btn = {Qt.LeftButton: "left", Qt.RightButton: "right", Qt.MiddleButton: "middle"}.get(e.button())
            if btn:
                self.send(["move", *self.map(e.position())]); self.send(["button", btn, True], True)

        def mouseReleaseEvent(self, e):
            btn = {Qt.LeftButton: "left", Qt.RightButton: "right", Qt.MiddleButton: "middle"}.get(e.button())
            if btn:
                self.send(["button", btn, False], True)

        def wheelEvent(self, e):
            d = e.angleDelta()
            self.send(["scroll", -round(d.x() / 120), -round(d.y() / 120)], True)

        def event(self, e):
            from PySide6.QtCore import QEvent
            if e.type() in (QEvent.KeyPress, QEvent.KeyRelease) and self.active:
                self.key(e, e.type() == QEvent.KeyPress)
                return True
            return super().event(e)

        def key(self, e, down: bool):
            if e.isAutoRepeat():
                return
            k = e.key()
            if k in (Qt.Key_Control, Qt.Key_Alt):
                (self.mods.add if down else self.mods.discard)(k)
                if down and self.mods >= {Qt.Key_Control, Qt.Key_Alt}:
                    # let go: release what we pressed in the desktop, stop sending
                    for code in (29, 56):
                        self.send(["key", code, False])
                    self.flush()
                    self.mods.clear()
                    self.let_go = True
                    self.set_active(False)
                    return
            code = self.evdev(e)
            if code:
                self.send(["key", code, down], True)

        @staticmethod
        def evdev(e) -> int:
            if sys.platform.startswith("linux"):
                n = e.nativeScanCode()
                return n - 8 if n > 8 else 0          # XKB keycode -> evdev
            if sys.platform == "win32":                 # PC set-1 scan code = evdev code; bit 8 = extended key
                n = e.nativeScanCode()
                if n & 0x100:
                    return WIN_EXTENDED.get(n & 0xFF, 0)
                return n if 0 < n <= 88 else 0
            return 0

        def leaveEvent(self, _):
            pass

    class Tile(QFrame):
        def __init__(self, page, d: dict):
            super().__init__()
            self.setObjectName("desktop-tile")
            self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)      # equal columns, whatever the text
            self.page, self.id = page, d["id"]
            v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
            self.screen = Screen(d["label"])
            self.screen.setCursor(Qt.PointingHandCursor)
            self.screen.mousePressEvent = lambda e: page.window.open_desktop(self.id)
            v.addWidget(self.screen)
            row = QHBoxLayout(); row.setSpacing(8); row.setContentsMargins(2, 0, 0, 0)
            self.badge_box = QHBoxLayout(); self.badge_box.setContentsMargins(0, 0, 0, 0)
            row.addLayout(self.badge_box)
            self.name = label(d["name"], "font-size:14px;font-weight:600")
            self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            row.addWidget(self.name, 1)
            self.btns = QHBoxLayout(); self.btns.setSpacing(2); self.btns.setContentsMargins(0, 0, 0, 0)
            row.addLayout(self.btns)
            words = QVBoxLayout(); words.setSpacing(2); words.setContentsMargins(0, 0, 0, 0)
            words.addLayout(row)
            self.sub = StatusLine(lambda: page.window.open_failure(self.d["script"], "grid", self.d["label"]), 26)
            words.addWidget(self.sub)
            v.addLayout(words)
            self.key = None
            self.update_info(d)

        def update_info(self, d: dict):
            self.d = d
            okey = OWL_KEY[d["state"]]
            acts = ("error" if d["state"] == "error" else "done" if d["state"] == "done"
                    else "paused" if d["state"] == "paused" else "run")
            if (okey, acts) != self.key:
                self.key = (okey, acts)
                for box in (self.badge_box, self.btns):
                    clear(box)
                self.badge_box.addWidget(owl_state(okey))
                W = self.page.window
                name, desk = d["name"], d["label"]
                spec = {"run": [(I_PAUSE, f"Pause {name}", W.pause)], "paused": [(I_PLAY, f"Resume {name}", W.resume)],
                        "error": [], "done": []}[acts]
                if acts == "done":
                    spec.append((I_CLOSE, f"Close {desk}", W.close_desktop))
                else:
                    spec.append((I_STOP, f"Stop {name}", W.close_desktop))
                spec.append((I_OPEN, f"Open {desk}", W.open_desktop))
                for svg, nm, fn in spec:
                    b = icon_button(svg, nm, c["error_text"] if svg == I_STOP else None)
                    b.clicked.connect(lambda _=False, fn=fn: fn(self.id))
                    self.btns.addWidget(b)
            word, detail = tile_text(d)
            col = {"running": c["success_text"], "error": c["warning_text"]}.get(okey, c["text"])
            self.sub.set(word, col, detail, d["state"] == "error" and not d.get("failed_start") and not d.get("window_closed"))
            self.screen.pct = (d["step"] / d["steps"]) if d["steps"] else 0
            if d["state"] == "done":
                self.screen.pct = 1.0
            self.screen.setAccessibleName(f"Open {d['label']}: {d['name']}, {word}")
            self.screen.update()

        def resizeEvent(self, e):
            w = self.width()
            self.screen.setFixedSize(w, round(w * 9 / 16))
            self.setFixedHeight(self.screen.height() + 8 + self.layout().itemAt(1).sizeHint().height())
            super().resizeEvent(e)

    # ------------------------------------------------------------------ pages
    def centred(icon: QWidget, title: str, text: str, buttons: list, extra: QWidget | None = None) -> QWidget:
        box = QWidget(); box.setObjectName("empty-state")
        v = QVBoxLayout(box); v.setSpacing(8); v.setAlignment(Qt.AlignCenter)
        v.addWidget(icon, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        v.addWidget(label(title, "font-size:16px;font-weight:600"), 0, Qt.AlignHCenter)
        t = para(text, f"font-size:13px;color:{c['text_2']}")
        t.setAlignment(Qt.AlignCenter); t.setFixedWidth(380)
        t.ensurePolished(); t.setFixedHeight(t.heightForWidth(380))
        v.addWidget(t, 0, Qt.AlignHCenter)
        if extra is not None:
            v.addWidget(extra, 0, Qt.AlignHCenter)
        row = QHBoxLayout(); row.setSpacing(8); row.addStretch(1)
        for b in buttons:
            row.addWidget(b)
        row.addStretch(1)
        v.addSpacing(10)
        v.addLayout(row)
        return box

    class GridPage(QWidget):
        def __init__(self, window):
            super().__init__()
            self.window = window
            v = QVBoxLayout(self); v.setContentsMargins(0, 16 if gnome else 8, 0, 24); v.setSpacing(20)
            head = QHBoxLayout(); head.setSpacing(12); head.setContentsMargins(32, 0, 32, 0)
            words = QVBoxLayout(); words.setSpacing(2)
            self.summary = QWidget(); self.summary.setObjectName("desktops-summary")
            self.sum_row = QHBoxLayout(self.summary); self.sum_row.setContentsMargins(0, 0, 0, 0); self.sum_row.setSpacing(6)
            words.addWidget(self.summary)
            sub = QHBoxLayout(); sub.setSpacing(6)
            ic = QLabel(); ic.setPixmap(svg_icon(I_DESKTOPS, c["text_2"], 12, 12).pixmap(12, 12)); sub.addWidget(ic)
            self.count = label("", f"font-size:12px;color:{c['text_2']}"); sub.addWidget(self.count)
            sub.addSpacing(6)
            ic2 = QLabel(); ic2.setPixmap(svg_icon(I_MEM, c["text_2"], 12, 12).pixmap(12, 12)); sub.addWidget(ic2)
            self.mem = label("", f"font-size:12px;color:{c['text_2']}"); sub.addWidget(self.mem)
            sub.addStretch(1)
            words.addLayout(sub)
            head.addLayout(words, 1)
            nb = seg(I_PLUS, "New desktop", "new-desktop", filled=True)
            nb.setStyleSheet(f"QPushButton{{border:0;border-radius:6px;background:{c['accent']}}}")
            nb.clicked.connect(window.new_dialog)
            head.addWidget(nb)
            self.new_b = nb
            v.addLayout(head)
            # Windows: one Sandbox at a time, its window stays minimized (DesktopsWindows board)
            self.note = QFrame(); self.note.setObjectName("sandbox-note")
            nl = QHBoxLayout(self.note); nl.setContentsMargins(14, 10, 14, 10); nl.setSpacing(10)
            nl.addWidget(icon_label(I_INFO, c["info"], 14), 0, Qt.AlignTop)
            self.note_t = para("", "font-size:13px")
            nl.addWidget(self.note_t, 1)
            self.closed = QFrame(); self.closed.setObjectName("desktop-error")
            cl = QVBoxLayout(self.closed); cl.setContentsMargins(16, 16, 16, 16); cl.setSpacing(10)
            self.closed_t = label("", "font-size:15px;font-weight:600"); self.closed_t.setWordWrap(True); cl.addWidget(self.closed_t)
            self.closed_s = para("", f"font-size:13px;color:{c['text_2']}"); cl.addWidget(self.closed_s)
            cb = QHBoxLayout(); cb.setSpacing(8)
            self.again_b = button("", I_PLAY, "primary", "run-again"); self.again_b.clicked.connect(lambda: window.start_again(self.closed_id))
            self.close_b = button("", I_CLOSE, "plain"); self.close_b.clicked.connect(lambda: window.close_desktop(self.closed_id))
            cb.addWidget(self.again_b); cb.addWidget(self.close_b); cb.addStretch(1); cl.addLayout(cb)
            self.closed_id = None
            for w_ in (self.note, self.closed):
                wrap = QHBoxLayout(); wrap.setContentsMargins(32, 0, 32, 0); wrap.addWidget(w_); v.addLayout(wrap)
                w_.hide()
            self.grid_w = QWidget(); self.grid_w.setObjectName("desktop-grid")
            self.grid_w.setAccessibleName("Private desktops")
            self.grid = QGridLayout(self.grid_w); self.grid.setContentsMargins(32, 0, 32, 0)   # the board's grid spans the page
            self.grid.setHorizontalSpacing(24); self.grid.setVerticalSpacing(24)
            for i in range(3):
                self.grid.setColumnStretch(i, 1)
                ghost = QWidget(); ghost.setObjectName("_col"); ghost.setFixedHeight(0)   # equal columns, even with one tile
                ghost.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                self.grid.addWidget(ghost, 0, i, Qt.AlignTop)       # shares row 0 with the tiles: no extra gap
            scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
            scroll.setStyleSheet("background:transparent"); scroll.setObjectName("_scroll")
            holder = QWidget(); hv = QVBoxLayout(holder); hv.setContentsMargins(0, 0, 0, 0)
            hv.addWidget(self.grid_w); hv.addStretch(1)
            scroll.setWidget(holder)
            v.addWidget(scroll, 1)
            self.tiles: dict[int, Tile] = {}
            self.sel = 0
            self.setFocusPolicy(Qt.StrongFocus)
            self._sum = None

        def update_info(self, st: dict):
            single = bool(st.get("one_at_a_time"))
            ds = [{**d, "sandbox": single} for d in st["desktops"]]
            shut = next((d for d in ds if d.get("window_closed") and d["state"] == "error"), None)
            self.new_b.setEnabled(not (single and ds))
            self.note.setVisible(single and bool(ds) and shut is None)
            if single and ds:
                lab = ds[0]["label"]
                self.note_t.setText(
                    "Windows runs one Sandbox at a time. A <b>Windows Sandbox</b> window opens in your taskbar, minimized: "
                    "leave it open while the script runs." if ds[0]["state"] == "starting" else
                    f"One Sandbox at a time: close {lab} to start another. Its <b>Windows Sandbox</b> window stays "
                    "minimized in your taskbar; closing it stops the desktop.")
            self.closed.setVisible(shut is not None)
            if shut is not None:
                n, lab = max(shut["step"], 1), shut["label"]
                self.closed_id = shut["id"]
                self.closed_t.setText(f"{lab} stopped at step {n}: its Windows Sandbox window was closed")
                ran = ("Nothing ran yet" if n == 1 else "Step 1 ran" if n == 2 else "Steps 1 and 2 ran" if n == 3
                       else f"Steps 1 to {n - 1} ran")
                self.closed_s.setText("jander can only see and type in a Sandbox while its window is open. Minimized is "
                                      f"fine. {ran}; your own screen wasn’t touched.")
                self.again_b.setText(f"  Start again from step {n}")
                self.close_b.setText(f"  Close {lab}")
            parts = summary_parts(ds)
            if parts != self._sum:
                self._sum = parts
                clear(self.sum_row)
                for i, (key, words) in enumerate(parts):
                    if i:
                        self.sum_row.addSpacing(8)
                    self.sum_row.addWidget(owl_state(key))
                    self.sum_row.addWidget(label(words, "font-size:14px;font-weight:600"))
                self.sum_row.addStretch(1)
            n = len(ds)
            self.count.setText(f"{n} private desktop{'s' if n != 1 else ''}")
            self.mem.setText(memory_words(st.get("memory_mb", 0)))
            ids = [d["id"] for d in ds]
            if list(self.tiles) != ids:
                for t in self.tiles.values():
                    self.grid.removeWidget(t); t.hide(); t.deleteLater()
                self.tiles = {}
                for i, d in enumerate(ds):
                    t = Tile(self, d)
                    self.tiles[d["id"]] = t
                    self.grid.addWidget(t, i // 3, i % 3)
                self.sel = min(self.sel, max(0, n - 1))
            else:
                for d in ds:
                    self.tiles[d["id"]].update_info(d)
            for i, t in enumerate(self.tiles.values()):
                t.screen.setStyleSheet("")
                t.screen.frame_on = self.hasFocus() and i == self.sel
                t.screen.update()

        def keyPressEvent(self, e):
            ids = list(self.tiles)
            if not ids:
                return super().keyPressEvent(e)
            k = e.key()
            moves = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -3, Qt.Key_Down: 3}
            if k in moves:
                self.sel = max(0, min(len(ids) - 1, self.sel + moves[k]))
            elif k in (Qt.Key_Return, Qt.Key_Enter):
                self.window.open_desktop(ids[self.sel])
            elif k == Qt.Key_Space:
                t = self.tiles[ids[self.sel]]
                (self.window.resume if t.d["state"] == "paused" else self.window.pause)(t.id)
            elif k == Qt.Key_Delete:
                self.window.close_desktop(ids[self.sel])
            else:
                return super().keyPressEvent(e)
            for i, t in enumerate(self.tiles.values()):
                t.screen.frame_on = i == self.sel
                t.screen.update()

    class FocusPage(QWidget):
        def __init__(self, window):
            super().__init__()
            self.window = window
            v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
            bar = QWidget(); bar.setObjectName("focus-bar")
            b = QHBoxLayout(bar); b.setContentsMargins(16, 10 if gnome else 6, 24, 12); b.setSpacing(10)
            back = icon_button(I_BACK, "Back to all desktops"); back.clicked.connect(window.show_grid)
            b.addWidget(back)
            self.badge = QHBoxLayout(); self.badge.setContentsMargins(0, 0, 0, 0); b.addLayout(self.badge)
            words = QVBoxLayout(); words.setSpacing(0)
            self.name = label("", "font-size:14px;font-weight:600"); words.addWidget(self.name)
            self.sub = label("", f"font-size:12px;color:{c['text_2']}"); words.addWidget(self.sub)
            b.addLayout(words, 1)
            self.pause_b = seg(I_PAUSE, "Pause", "pause"); self.pause_b.clicked.connect(lambda: window.pause(window.focused))
            self.stop_b = seg(I_STOP, "Stop", "stop", colour=c["error_text"]); self.stop_b.clicked.connect(lambda: window.close_desktop(window.focused))
            self.take_b = seg(I_HAND, "Take over", "take-over"); self.take_b.clicked.connect(window.take_over)
            self.give_b = seg(I_PLAY, "Give back to jander", "give-back", filled=True); self.give_b.clicked.connect(window.give_back)
            self.resume_b = seg(I_PLAY, "Resume", "resume"); self.resume_b.clicked.connect(lambda: window.resume(window.focused))
            grp = ButtonGroup("focus-actions")
            for w in (self.pause_b, self.resume_b, self.stop_b, self.take_b, self.give_b):
                grp.add(w)
            b.addWidget(grp)
            v.addWidget(bar)
            self.track = QFrame(); self.track.setFixedHeight(4)
            self.track.setStyleSheet(f"background:{c['surface_2']};border-radius:2px")
            self.fill = QFrame(self.track); self.fill.setFixedHeight(4)
            self.fill.setStyleSheet(f"background:{c['accent']};border-radius:2px")
            tw = QWidget(); tl = QHBoxLayout(tw); tl.setContentsMargins(64, 0, 24, 12); tl.addWidget(self.track)
            self.track_w = tw
            v.addWidget(tw)
            self.view = LiveView(window)
            vw = QHBoxLayout(); vw.setContentsMargins(24, 0, 24, 0); vw.addStretch(1); vw.addWidget(self.view); vw.addStretch(1)
            v.addLayout(vw)
            self.note = QWidget(); nl = QHBoxLayout(self.note); nl.setContentsMargins(24, 12, 24, 0); nl.setSpacing(8)
            nl.addStretch(1)
            self.note_text = label("", f"font-size:12px;color:{c['text_2']}"); nl.addWidget(self.note_text)
            nl.addStretch(1)
            v.addWidget(self.note)
            self.hint = QWidget(); self.hint.setObjectName("takeover-hint")
            hl = QHBoxLayout(self.hint); hl.setContentsMargins(24, 12, 24, 0); hl.setSpacing(8); hl.addStretch(1)
            self.hint_a = label("", f"font-size:12px;color:{c['text_2']}"); hl.addWidget(self.hint_a)
            hl.addWidget(kbd("Ctrl")); hl.addWidget(kbd("Alt"))
            hl.addWidget(label("to let go of them.", f"font-size:12px;color:{c['text_2']}")); hl.addStretch(1)
            v.addWidget(self.hint)
            v.addStretch(1)
            self._key = None

        def update_info(self, d: dict):
            okey = OWL_KEY[d["state"]]
            if okey != self._key:
                self._key = okey
                clear(self.badge)
                self.badge.addWidget(owl_state(okey))
            word, detail = tile_text(d)
            col = {"running": c["success_text"], "error": c["warning_text"]}.get(okey, c["text"])
            self.name.setText(d["name"])
            self.sub.setText(f'<b style="color:{col};font-weight:600">{word}</b> · {detail}')
            taken, st = d.get("taken"), d["state"]
            live = st in ("running", "starting", "paused")
            self.pause_b.setVisible(live and st != "paused" and not taken)
            self.resume_b.setVisible(st == "paused" and not taken)
            self.stop_b.setVisible((live or st == "error") and not taken)
            self.take_b.setVisible(live and not taken)
            self.give_b.setVisible(bool(taken))
            self.track_w.setVisible(not taken)
            self.fill.setFixedWidth(round(self.track.width() * (d["step"] / d["steps"] if d["steps"] else 0)))
            self.note.setVisible(not taken)
            self.hint.setVisible(bool(taken))
            w, h = d["size"]
            self.view.dsize = (w, h)
            self.view.setAccessibleName(f"{d['label']}, live")
            self.note_text.setText(f"{d['label']} · {w} × {h} · live at full rate while open; "
                                   "the other desktops stay as small previews")
            self.hint_a.setText(f"Your mouse and keys go to {d['label']} while the pointer is over it. Press")

    class StatePage(QWidget):
        """Turned off, mutter missing, Windows Sandbox off, Windows Home, no desktops open."""
        def __init__(self, window):
            super().__init__()
            self.window = window
            self.v = QVBoxLayout(self); self.v.setContentsMargins(28, 28, 28, 28)
            self.kind = None

        def show_kind(self, kind: str, each_mb: int):
            if kind == self.kind:
                return
            self.kind = kind
            clear(self.v)
            W = self.window
            if kind == "off":
                b = button("Turn on private desktops", I_POWER, "primary", "turn-on"); b.clicked.connect(W.turn_on)
                note = num(label(f"Each open desktop uses about {each_mb} MB of memory. Works offline.",
                                 f"font-size:12px;color:{c['text_2']}"))
                box = centred(owl(48), "Let jander work out of sight",
                              "A private desktop is an invisible screen with its own mouse and keyboard. jander runs a "
                              "script there while you keep working on yours.", [b], note)
            elif kind == "mutter-missing":
                b = button("Check again", I_RETRY, "plain", "check-again"); b.clicked.connect(W.refresh)
                cmd = QFrame(); cmd.setObjectName("install-command"); cmd.setFixedWidth(320)
                cl = QHBoxLayout(cmd); cl.setContentsMargins(12, 4, 4, 4)
                cl.addWidget(label("sudo apt install mutter", "font-family:'JetBrains Mono',monospace;font-size:13px"), 1)
                cp = icon_button(I_COPY, "Copy command", size=14)
                cp.clicked.connect(lambda: QGuiApplication.clipboard().setText("sudo apt install mutter"))
                cl.addWidget(cp)
                box = centred(owl(48, c["text_2"]), "Private desktops need mutter",
                              "jander starts each desktop with GNOME's mutter, which isn't installed. Install it in a "
                              "terminal, then check again. jander never installs it for you.", [b], cmd)
            elif kind == "sandbox-off":
                o = button("Open Windows Features", I_EXT, "primary")
                o.clicked.connect(W.open_features)
                b = button("Check again", I_RETRY, "plain"); b.clicked.connect(W.refresh)
                box = centred(owl(48, c["text_2"]), "Turn on Windows Sandbox",
                              "On Windows, each private desktop is a Windows Sandbox. Tick Windows Sandbox in Windows "
                              "Features, restart, then check again.", [o, b])
            elif kind == "windows-home":
                b = button("Choose jander's monitor", I_MONITOR, "plain", "choose-monitor")
                box = centred(owl(48, c["text_2"]), "Private desktops need Windows Pro",
                              "Windows Home has no Sandbox. Give jander a monitor of its own instead: it works there "
                              "while you use the others.", [b])
            else:      # empty
                b = button("New desktop", I_PLUS, "primary"); b.clicked.connect(W.new_dialog)
                box = centred(owl(48), "No desktops open",
                              "Run a script on a new desktop and watch it here. Close a desktop to free its memory.", [b])
            self.v.addWidget(box)

    class ErrorPage(QWidget):
        """A desktop that didn't start: the tile and the reason (DesktopsSetup board)."""
        def __init__(self, window):
            super().__init__()
            self.window = window
            outer = QVBoxLayout(self); outer.setContentsMargins(28, 28, 28, 28)
            row = QHBoxLayout(); row.setSpacing(20); row.setAlignment(Qt.AlignTop)
            left = QVBoxLayout(); left.setSpacing(8)
            noshot = label("No picture", name="_noshot"); noshot.setFixedSize(240, 135); noshot.setAlignment(Qt.AlignCenter)
            left.addWidget(noshot)
            t = QHBoxLayout(); t.setSpacing(8)
            t.addWidget(owl_state("error"), 0, Qt.AlignTop)
            tw = QVBoxLayout(); tw.setSpacing(0)
            self.t_name = label("", "font-size:14px;font-weight:600"); tw.addWidget(self.t_name)
            self.t_sub = label("", f"font-size:12px;color:{c['text_2']}"); self.t_sub.setWordWrap(True); tw.addWidget(self.t_sub)
            t.addLayout(tw, 1); left.addLayout(t); left.addStretch(1)
            lw = QWidget(); lw.setLayout(left); lw.setFixedWidth(240)
            row.addWidget(lw)
            right = QWidget(); right.setObjectName("desktop-error")
            rv = QVBoxLayout(right); rv.setContentsMargins(0, 0, 0, 0); rv.setSpacing(10)
            self.title = label("", "font-size:15px;font-weight:600"); rv.addWidget(self.title)
            self.why = para("", f"font-size:13px;color:{c['text_2']}"); rv.addWidget(self.why)
            bl = QHBoxLayout(); bl.setSpacing(8)
            again = button("Try again", I_RETRY, "plain"); again.clicked.connect(window.try_again); bl.addWidget(again)
            copy = button("Copy details", I_COPY, "quiet"); copy.clicked.connect(window.copy_details); bl.addWidget(copy)
            bl.addStretch(1); rv.addLayout(bl); rv.addStretch(1)
            row.addWidget(right, 1)
            back = QHBoxLayout(); bk = icon_button(I_BACK, "Back to all desktops"); bk.clicked.connect(window.show_grid)
            back.addWidget(bk); back.addStretch(1)
            outer.addLayout(back); outer.addLayout(row); outer.addStretch(1)

        def update_info(self, d: dict):
            self.t_name.setText(d["name"])
            self.t_sub.setText(f'<b style="color:{c["warning_text"]};font-weight:600">Needs a look</b> · {d["label"]} didn\'t start')
            self.title.setText(f"{d['label']} didn't start")
            self.why.setText(f"{d['error']}. Nothing ran, and your own screen wasn't touched.")

    class NewDialog(QFrame):
        """New desktop: Script and Screen size, memory cost up front. Enter starts, Esc cancels."""
        def __init__(self, window):
            super().__init__(window)
            self.setObjectName("new-desktop-dialog")
            self.setAccessibleName("New desktop")
            self.window = window
            self.setFixedWidth(400)
            v = QVBoxLayout(self); v.setContentsMargins(21, 21, 21, 21); v.setSpacing(16)   # 20 px inside its 1 px border
            v.addWidget(label("New desktop", "font-size:16px;font-weight:600"))
            f1 = QVBoxLayout(); f1.setSpacing(6); f1.addWidget(label("Script", "font-size:13px;font-weight:600"))
            self.script = QComboBox(); self.script.setObjectName("_script"); f1.addWidget(self.script); v.addLayout(f1)
            self.size_box = QWidget(); f2 = QVBoxLayout(self.size_box); f2.setContentsMargins(0, 0, 0, 0); f2.setSpacing(6)
            f2.addWidget(label("Screen size", "font-size:13px;font-weight:600"))
            self.size = QComboBox(); self.size.setObjectName("_size"); f2.addWidget(self.size)
            f2.addWidget(label("The size the script was recorded at.", f"font-size:12px;color:{c['text_2']}"))
            v.addWidget(self.size_box)
            for cb in (self.script, self.size):          # the select's own list (the board's <select>)
                cb.view().window().setObjectName("_select-list")
            self.cost = num(para("", f"font-size:12px;color:{c['text_2']}")); v.addWidget(self.cost)
            bl = QHBoxLayout(); bl.setSpacing(8); bl.addStretch(1)
            cancel = button("Cancel", kind="plain"); cancel.clicked.connect(self.hide); bl.addWidget(cancel)
            start = button("Start", I_PLAY, "primary"); start.clicked.connect(self.start); bl.addWidget(start)
            v.addLayout(bl)
            self.hide()

        def open(self, st: dict):
            self.script.clear()
            for s in scripts():
                self.script.addItem(s["name"], s["path"])
            self.size.clear()
            for w, h in st.get("sizes", [[1920, 1080]]):
                self.size.addItem(f"{w} × {h}", (w, h))
            self.size_box.setVisible(bool(st.get("sizes", [[1920, 1080]])))     # Windows: the Sandbox's window size
            if st.get("one_at_a_time"):
                self.cost.setText(f"A Windows Sandbox: {memory_words(st.get('each_mb', 2150))} and about "
                                  f"{st.get('start_s', 50)} s to start. Its window waits minimized in your taskbar; leave it "
                                  "open. The desktop stays after the script ends, so you can see how it went.")
            else:
                self.cost.setText(f"Uses about {st.get('each_mb', 265)} MB while open. The desktop stays after the script "
                                  "ends, so you can see how it went.")
            self.show()
            self.layout().activate()
            self.setFixedHeight(self.layout().totalHeightForWidth(400))     # just its content (wrapped text included)
            p = self.parentWidget()
            self.move((p.width() - self.width()) // 2, (p.height() - self.height()) // 2)
            self.raise_(); self.script.setFocus()

        def start(self):
            path = self.script.currentData()
            if path:
                self.window.start_new(path, self.size.currentData())
            self.hide()

        def keyPressEvent(self, e):
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.start()
            elif e.key() == Qt.Key_Escape:
                self.hide()
            else:
                super().keyPressEvent(e)

    from ..script import trash_script

    def confirm_delete(parent, name: str) -> bool:
        """The boards' script-delete-confirm: Cancel is the default; Move to Trash in error red."""
        from PySide6.QtWidgets import QDialog
        d = QDialog(parent); d.setObjectName("script-delete-confirm"); d.setWindowTitle("Delete script")
        d.setFixedWidth(420); d.setStyleSheet(f"#script-delete-confirm{{background:{c['surface']}}}")
        v = QVBoxLayout(d); v.setContentsMargins(20, 20, 20, 20); v.setSpacing(12)
        v.addWidget(label(f"Delete {name}?", "font-size:16px;font-weight:600"))
        body = label("It moves to the Trash with its pictures, so you can restore it from there. "
                     "Schedules and hotkeys that run it stop working.", "font-size:13px")
        body.setWordWrap(True); v.addWidget(body)
        row = QHBoxLayout(); row.addStretch(1); row.setSpacing(8)
        cancel = button("Cancel", "", "plain", "script-delete-cancel"); cancel.clicked.connect(d.reject)
        ok = button("Move to Trash", "", "plain", "script-delete-ok"); ok.clicked.connect(d.accept)
        ok.setStyleSheet(f"QPushButton{{background:{c['error_text']};color:{c['bg']};border:0;border-radius:6px;"
                         f"padding:0 14px;font-weight:700}}")
        row.addWidget(cancel); row.addWidget(ok); v.addLayout(row)
        cancel.setDefault(True); cancel.setAutoDefault(True); ok.setAutoDefault(False); cancel.setFocus()
        return d.exec() == QDialog.Accepted

    from types import SimpleNamespace
    from . import script_pages
    ScriptsList, ScriptView, FailureView = script_pages.make(SimpleNamespace(
        c=c, gnome=gnome, label=label, button=button, icon_button=icon_button, owl_state=owl_state, kbd=kbd,
        clear=clear, svg_icon=svg_icon, icon_label=icon_label, StatusLine=StatusLine, ButtonGroup=ButtonGroup, seg=seg, lone=lone))

    # ------------------------------------------------------------------ the window
    class Window(QWidget):
        def __init__(self):
            flags = Qt.Window | (Qt.FramelessWindowHint if gnome else Qt.Window)
            super().__init__(None, flags)
            self.setObjectName("jander-window")
            self.setWindowTitle("jander")
            self.setWindowIcon(svg_icon(OWL_SVG.format(s=64, body=OWL_BODY, cuts=OWL_CUTS, c=GREEN), "", 64, 64))
            self.resize(WIN_W, WIN_H)
            self.setStyleSheet(qss)
            if gnome:
                self.setAttribute(Qt.WA_TranslucentBackground)
            self.st: dict = {"desktops": [], "on": False, "ready": False, "reason": "off"}
            self.focused: int | None = None
            self.view = "grid"            # grid | focus | error
            self.section = "desktops"     # desktops | scripts
            self.sview = "list"           # list | script | failure (Scripts section)
            self.lst: dict = {"scripts": [], "folder": ""}
            self.script_path = ""         # the open script (or the failed one)
            self.fail_back, self.fail_here = "list", None
            self.detail: dict | None = None
            self.taken = False
            root = QHBoxLayout(self); root.setContentsMargins(1, 1, 1, 1) if gnome else root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)
            # sidebar
            side = QFrame(); side.setObjectName("_side"); side.setFixedWidth(240)
            sv = QVBoxLayout(side); sv.setContentsMargins(10, 0 if gnome else 8, 10, 12); sv.setSpacing(2)
            if gnome:
                brand = QHBoxLayout(); brand.setContentsMargins(6, 0, 6, 0); brand.setSpacing(10)
                brand.addWidget(owl(20)); brand.addWidget(label("jander", "font-size:15px;font-weight:600")); brand.addStretch(1)
                bw = QWidget(); bw.setFixedHeight(48); bw.setLayout(brand); bw.setObjectName("_brand")
                sv.addWidget(bw)
            navw = QWidget(); navw.setObjectName("window-nav"); nv = QVBoxLayout(navw)
            nv.setContentsMargins(0, 0, 0, 0); nv.setSpacing(2)
            self.nav_scripts = self.nav_item(I_SCRIPTS, "Scripts")
            self.nav_scripts.clicked.connect(self.open_scripts)
            self.nav_desktops = self.nav_item(I_DESKTOPS, "Desktops")
            self.nav_desktops.setProperty("on", True)
            self.nav_desktops.clicked.connect(self.show_desktops)
            self.nav_count = label("", f"font-size:12px;color:{c['text_2']}")
            nl = QHBoxLayout(self.nav_desktops); nl.setContentsMargins(0, 0, 10, 0); nl.addStretch(1); nl.addWidget(self.nav_count)
            nv.addWidget(self.nav_scripts); nv.addWidget(self.nav_desktops)
            sv.addWidget(navw); sv.addStretch(1)
            foot = QFrame(); foot.setObjectName("window-stop-key")
            # Stop everything and its keys on one row (like the edge panel); the words never shrink
            fl = QHBoxLayout(foot); fl.setContentsMargins(4, 12, 4, 2); fl.setSpacing(3)
            words = label("Stop everything", f"font-size:12px;color:{c['text_2']}")
            words.setMinimumWidth(words.sizeHint().width())
            fl.addWidget(words); fl.addStretch(1); fl.addSpacing(7)
            for k in stop_key.split("+"):
                fl.addWidget(kbd(k))
            sv.addWidget(foot)
            root.addWidget(side)
            # main
            main = QFrame(); main.setObjectName("_main"); main.setProperty("os", "gnome" if gnome else "windows")
            mv = QVBoxLayout(main); mv.setContentsMargins(0, 0, 0, 0); mv.setSpacing(0)
            if gnome:
                head = QWidget(); head.setObjectName("headerbar"); head.setFixedHeight(48)
                hl = QHBoxLayout(head); hl.setContentsMargins(10, 0, 10, 0)
                self.title = label("Desktops", "font-size:15px;font-weight:600"); self.title.setAlignment(Qt.AlignCenter)
                hl.addStretch(1)
                close = QPushButton(); close.setObjectName("_close"); close.setFixedSize(24, 24)
                close.setIcon(svg_icon(I_X, c["text"], 12, 12)); close.setAccessibleName("Close window")
                close.clicked.connect(self.hide)
                hl.addWidget(close)
                self.title.setParent(head)
                self.title.setAttribute(Qt.WA_TransparentForMouseEvents)   # it spans the bar: never cover Close
                self.title.lower()
                self.close_b = close
                head.resizeEvent = lambda e: self.title.setGeometry(0, 0, head.width(), head.height())
                head.mousePressEvent = lambda e: self.windowHandle().startSystemMove()
                mv.addWidget(head)
            else:
                self.title = label("Desktops", "font-size:20px;font-weight:600;padding:20px 32px 0")
                mv.addWidget(self.title)
            self.stack = QStackedWidget()
            self.grid = GridPage(self); self.focus = FocusPage(self); self.state_page = StatePage(self)
            self.error_page = ErrorPage(self)
            self.scripts_page, self.script_view, self.failure = ScriptsList(self), ScriptView(self), FailureView(self)
            for p in (self.grid, self.focus, self.state_page, self.error_page, self.scripts_page, self.script_view,
                      self.failure):
                self.stack.addWidget(p)
            mv.addWidget(self.stack, 1)
            root.addWidget(main, 1)
            self.dialog = NewDialog(self)
            self.frames = Frames()
            self.frames.got.connect(self.on_frame)
            self.timer = QTimer(self, interval=500, timeout=self.refresh)

        def nav_item(self, svg: str, text: str) -> QPushButton:
            b = QPushButton("  " + text); b.setObjectName("_nav"); b.setFixedHeight(36)
            b.setIcon(svg_icon(svg, c["text_2"], 16, 16)); b.setIconSize(QSize(16, 16))
            b.setCursor(Qt.PointingHandCursor)
            return b

        def paintEvent(self, _):
            if not gnome:
                return
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            path = QPainterPath(); path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
            p.fillPath(path, QColor(c["bg"]))
            p.setPen(QPen(QColor(win_border), 1)); p.drawPath(path)

        # -- data -------------------------------------------------------------------------
        def showEvent(self, e):
            if not self.timer.isActive():
                # the panel's open button lands on Desktops while any are open, else on Scripts
                try:
                    self.st = call("desktops") or self.st
                except Exception:  # noqa: BLE001
                    pass
                self.section = "desktops" if self.st.get("desktops") else "scripts"
                self.sview = "list"
            self.refresh()
            self.timer.start()
            super().showEvent(e)

        def hideEvent(self, e):
            self.timer.stop()
            self.frames.want = {}         # nothing while the window is hidden
            super().hideEvent(e)

        def refresh(self):
            try:
                st = call("desktops")
            except Exception:  # noqa: BLE001
                st = None
            if st:
                self.st = st
            if self.section == "scripts":
                try:
                    self.lst = call("scripts_list") or self.lst
                except Exception:  # noqa: BLE001
                    pass
            self.apply()

        def set_section(self, section: str):
            for b, on in ((self.nav_scripts, section == "scripts"), (self.nav_desktops, section == "desktops")):
                if b.property("on") != on:
                    b.setProperty("on", on)
                    b.style().unpolish(b); b.style().polish(b)

        def apply(self):
            st = self.st
            ds = st.get("desktops", [])
            self.nav_count.setText(str(len(ds)) if ds else "")
            if self.section == "scripts":
                return self.apply_scripts()
            self.set_section("desktops")
            byid = {d["id"]: d for d in ds}
            if not st.get("ready") and not ds:
                self.view, self.focused = "grid", None
                self.state_page.show_kind(st.get("reason") or "off", st.get("each_mb", 265))
                self.stack.setCurrentWidget(self.state_page)
                self.title.setText("Desktops")
                self.frames.want = {}
                return
            if self.focused not in byid:
                self.view, self.focused = "grid", None
            if self.view == "grid":
                if not ds:
                    self.state_page.show_kind("empty", st.get("each_mb", 265))
                    self.stack.setCurrentWidget(self.state_page)
                    self.frames.want = {}
                else:
                    self.grid.update_info(st)
                    self.stack.setCurrentWidget(self.grid)
                    self.frames.want = {d["id"]: (480, 270, TILE_FPS) for d in ds if not d.get("failed_start")}
                self.title.setText("Desktops")
            else:
                d = byid[self.focused]
                self.title.setText(d["label"])
                if d.get("failed_start"):
                    self.error_page.update_info(d)
                    self.stack.setCurrentWidget(self.error_page)
                    self.frames.want = {}
                else:
                    self.taken = bool(d.get("taken"))
                    self.focus.update_info(d)
                    self.stack.setCurrentWidget(self.focus)
                    if self.taken and not self.focus.view.active and not self.focus.view.let_go:
                        self.focus.view.set_active(True)
                    if not self.taken and self.focus.view.active:
                        self.focus.view.set_active(False)
                    self.focus.view.frame_on = self.taken
                    self.frames.want = {d["id"]: (960, 540, FOCUS_FPS)}

        def on_frame(self, id_: int, img: QImage):
            if self.view == "focus" and id_ == self.focused:
                self.focus.view.set_image(img)
            elif id_ in self.grid.tiles:
                self.grid.tiles[id_].screen.set_image(img)

        # -- actions ----------------------------------------------------------------------
        def _do(self, method, **kw):
            try:
                call(method, **kw)
            except Exception:  # noqa: BLE001
                pass
            self.refresh()

        def turn_on(self):
            self._do("desktops_on", on=True)

        def new_dialog(self):
            self.dialog.open(self.st)

        def start_new(self, path: str, size):
            try:
                d = call("desktop_new", script=path, **({"size": list(size)} if size else {}))
            except Exception:  # noqa: BLE001
                d = None
            self.refresh()
            return d

        def pause(self, id_):
            self._do("desktop_pause", id=id_)

        def resume(self, id_):
            self._do("desktop_resume", id=id_)

        def start_again(self, id_):
            """Windows: open the closed Sandbox window again and run from the step it stopped at."""
            d = next((d for d in self.st.get("desktops", []) if d["id"] == id_), None)
            if d is not None:
                self._do("desktop_rerun", id=id_, start=max(d["step"], 1) - 1)

        def close_desktop(self, id_):
            if id_ == self.focused:
                self.show_grid()
            self._do("desktop_close", id=id_)

        def open_desktop(self, id_):
            self.focused, self.view = id_, "focus"
            byid = {d["id"]: d for d in self.st.get("desktops", [])}
            if id_ in byid and byid[id_].get("failed_start"):
                self.view = "error"
            self.focus.view.img = None
            self.apply()

        def show_grid(self):
            self.section = "desktops"
            if self.taken:
                self.focus.view.set_active(False)
            self.view, self.focused = "grid", None
            self.apply()

        def take_over(self):
            self.focus.view.let_go = False
            self._do("desktop_take_over", id=self.focused)

        def give_back(self):
            self.focus.view.set_active(False)
            self._do("desktop_give_back", id=self.focused)

        def try_again(self):
            d = next((d for d in self.st.get("desktops", []) if d["id"] == self.focused), None)
            if d:
                self.close_desktop(d["id"])
                self.start_new(d["script"], d["size"])

        def copy_details(self):
            d = next((d for d in self.st.get("desktops", []) if d["id"] == self.focused), None)
            if d:
                QGuiApplication.clipboard().setText(f"{d['label']} ({d['name']}, {d['size'][0]}x{d['size'][1]}) "
                                                    f"didn't start: {d['error']}")

        # -- Scripts section ----------------------------------------------------------------
        def apply_scripts(self):
            self.set_section("desktops" if self.sview == "failure" and self.fail_back == "grid" else "scripts")
            self.frames.want = {}
            desks = bool(self.st.get("ready"))
            row = next((s for s in self.lst.get("scripts", []) if s["path"] == self.script_path), None)
            if self.sview == "failure" and self.failure.f:
                self.stack.setCurrentWidget(self.failure)
                return
            if self.sview == "script" and self.script_path:
                last = (row or {}).get("last") or {}
                stamp = [(row or {}).get("modified"), last.get("state"), last.get("finished")]
                if self.detail is None or self.detail.get("stamp") != stamp:
                    try:
                        self.detail = {**call("script_detail", path=self.script_path), "stamp": stamp}
                    except Exception:  # noqa: BLE001  (gone, or not a script any more)
                        self.detail = None
                if self.detail:
                    self.script_view.update_info(self.detail, row, desks)
                    self.stack.setCurrentWidget(self.script_view)
                    self.title.setText(self.detail["name"])
                    return
            self.sview = "list"
            self.scripts_page.update_info(self.lst, desks)
            self.stack.setCurrentWidget(self.scripts_page)
            self.title.setText("Scripts")

        def open_scripts(self):
            self.show_scripts()

        def show_scripts(self):
            self.section, self.sview = "scripts", "list"
            self.refresh()

        def show_desktops(self):
            self.section, self.sview = "desktops", "list"
            self.show_grid()

        def open_script(self, path: str):
            self.section, self.sview, self.script_path, self.detail = "scripts", "script", path, None
            self.refresh()

        def open_failure(self, path: str, back: str = "list", here: str | None = None):
            """See why: the Failure page. ``back`` is where Back returns (list, script or grid);
            ``here`` names the private desktop it failed on, while that desktop is open."""
            try:
                f = call("script_failure", path=path)
            except Exception:  # noqa: BLE001
                f = None
            if not f:
                return
            here = here or f.get("where") or None
            self.fail_here = here if here in {d["label"] for d in self.st.get("desktops", [])} else None
            self.script_path, self.fail_back = path, back
            self.section, self.sview = "scripts", "failure"
            self.failure.update_info(f, self.fail_here)
            self.title.setText(self.fail_here or f["name"])
            self.apply()
            self.failure.setFocus()

        def failure_back(self):
            back = self.fail_back
            self.failure.f = {}
            if back == "grid":
                self.show_desktops()
            elif back == "script":
                self.open_script(self.script_path)
            else:
                self.show_scripts()

        def apply_fix(self, kind: str):
            f = self.failure.f
            if kind == f.get("applied"):
                return
            try:
                f = call("script_fix", path=self.script_path, kind=kind)
            except Exception:  # noqa: BLE001
                return
            if f:
                self.failure.update_info(f, self.fail_here)

        def undo_fix(self):
            try:
                if call("script_undo", path=self.script_path):
                    f = call("script_failure", path=self.script_path)
                    if f:
                        self.failure.update_info(f, self.fail_here)
            except Exception:  # noqa: BLE001
                pass

        def run_again(self):
            n = self.failure.f.get("step", 1) - 1
            d = next((d for d in self.st.get("desktops", []) if d["label"] == self.fail_here), None)
            try:
                if d is not None:
                    call("desktop_rerun", id=d["id"], start=n)
                else:
                    call("submit", kind="play", params={"path": self.script_path, "start": n})
            except Exception:  # noqa: BLE001
                pass
            self.failure_back()

        def run_script(self, path: str):
            try:
                call("submit", kind="play", params={"path": path})
            except Exception:  # noqa: BLE001
                pass
            self.refresh()

        def stop_script(self, path: str):
            """Stop one script: its job on this screen, or the private desktop it runs on."""
            row = next((s for s in self.lst.get("scripts", []) if s["path"] == path), None) or {}
            where = (row.get("last") or {}).get("where")
            try:
                d = next((d for d in self.st.get("desktops", []) if d["label"] == where), None) if where else None
                if d is not None:
                    call("desktop_close", id=d["id"])
                else:
                    for j in call("jobs") or []:
                        if j.get("kind") == "play" and (j.get("params") or {}).get("path") == path and \
                                j.get("state") in ("queued", "running", "paused"):
                            call("cancel", id=j["id"])
            except Exception:  # noqa: BLE001
                pass
            self.refresh()

        def run_on_desktop(self, path: str):
            """A new private desktop at the size the script was recorded at (if jander offers it)."""
            size = (self.detail or {}).get("screen") if (self.detail or {}).get("path") == path else None
            sizes = [tuple(s) for s in self.st.get("sizes", [[1920, 1080]])]
            self.start_new(path, tuple(size) if size and tuple(size) in sizes else sizes[0] if sizes else None)

        def edit_script(self, path: str):
            from .panel import _open_path
            _open_path(Path(path))

        def delete_script(self, path: str) -> bool:
            """Ask, then move the script and its own pictures (crops/<name>) to the Trash."""
            if not confirm_delete(self, Path(path).stem):
                return False
            trash_script(Path(path))
            self.show_scripts()
            return True

        def new_script(self):
            try:
                path = call("script_new")
            except Exception:  # noqa: BLE001
                return
            self.edit_script(path)
            self.open_script(path)

        def record(self):
            if record is not None:
                self.hide()            # the panel is the Recorder; the window would be in the way
                record()

        def open_features(self):
            import subprocess
            subprocess.Popen(["optionalfeatures.exe"])

        def keyPressEvent(self, e):
            if e.key() == Qt.Key_Escape and self.dialog.isVisible():
                self.dialog.hide()
            elif e.matches(QKeySequence.Undo) and self.stack.currentWidget() is self.failure:
                self.undo_fix()
            elif e.key() == Qt.Key_Escape and self.section == "scripts" and self.sview in ("script", "failure"):
                self.failure_back() if self.sview == "failure" else self.show_scripts()
            elif e.key() == Qt.Key_Escape and self.view in ("focus", "error") and not self.focus.view.active:
                self.show_grid()
            else:
                super().keyPressEvent(e)

        def resizeEvent(self, e):
            if self.dialog.isVisible():
                self.dialog.move((self.width() - self.dialog.width()) // 2, (self.height() - self.dialog.height()) // 2)
            super().resizeEvent(e)

    return Window()
