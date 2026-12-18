"""UI fidelity score: the built jander window against its approved boards (docs/SPEC.md "UI fidelity score").

For every window frame on a board (GNOME and Windows) and every theme, the app is built offscreen in the
same state and frame, at the board's size, and compared region by region (data-ui name = objectName):
  structure 40 %: board regions present in the app; app regions the board frame doesn't show count against
  layout    35 %: position and size of each matched region, per axis against a tolerance that scales with the
                  region (tolerance(): full marks within 10 % of its size, 1-4 px; none at 50 %, 6-24 px)
  style     25 %: the region's background, border and (one-line regions) text colour, its worst one
                  (OKLab dE x100: background and border full within 2, none at 12; text 3 and 15)
match = the weighted average. Defects cap it: every quality issue (quality.py), every board region missing
from the app, and every region with zero layout or zero style marks costs PENALTY points, so
page score = min(match, 100 - 5 x defects). The gate (90) reads the unrounded score.
A page's score is its lowest frame. Windows frames leave out the title bar (Windows draws it).
usage: .venv/bin/python tools/fidelity/score.py [--themes light,dark] [--out /tmp/fid]
"""
from __future__ import annotations

import argparse
import sys as _sys
_sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
import quality
import base64
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / "tests")]
WEIGHTS = (0.40, 0.35, 0.25)
QUALITY: list = [[]]          # design-quality issues of the last app frame (quality.py)
SKIP = {"jander-window", "titlebar"}
PICTURES = {"live-view", "seen"}            # a live picture inside: no style check (fixtures have none)


# -- app states, one per board frame ---------------------------------------------------------
def _svc():
    import test_script_pages_ui as T
    if len(T.DETAIL["steps"]) < 7:                 # the board shows seven steps
        T.DETAIL["steps"] += [{"verb": "Wait for", "what": "“Saved”", "sub": "", "when": "", "picture_png": ""},
                              {"verb": "Press", "what": "Ctrl+W", "sub": "", "when": "", "picture_png": ""}]
    return T.Svc()


def grid(w, s):
    from test_desktops_ui import desk
    s.st["desktops"] = [desk(1), desk(2, step=9, steps=12, doing="Type text"), desk(3, "error", error="“Rename” not found"),
                        desk(4, "paused", step=2, steps=5), desk(5, "done", step=8, steps=8, finished=time.time()),
                        desk(6, step=1, steps=4, doing="Open firefox")]
    s.st["memory_mb"] = 1620
    w.show_desktops()


def focus(w, s):
    grid(w, s); w.refresh(); w.open_desktop(1)


def takeover(w, s):
    focus(w, s); s.st["desktops"][0].update(taken=True, state="paused")


def scripts(w, s):
    w.show_scripts(); w.refresh()
    sp = w.scripts_page                                  # the board shows the second row selected
    sp.select(list(sp.rows.values())[1])


def one_script(w, s):
    w.show_scripts(); w.refresh(); w.open_script("/s/timesheet-sign-in.yaml")


def failure_here(w, s):
    w.show_scripts(); w.refresh(); w.open_failure("/s/timesheet-sign-in.yaml")


def failure_desktop(w, s):
    from test_desktops_ui import desk
    s.fail = {**s.fail, "where": "Desktop 2"}
    s.st["desktops"] = [desk(2, "error", error="“Connect” not found", name="timesheet-sign-in", script="/s/timesheet-sign-in.yaml")]
    w.show_scripts(); w.refresh(); w.open_failure("/s/timesheet-sign-in.yaml", here="Desktop 2")


def _sandbox(w, s, **kw):
    from test_desktops_ui import desk
    s.st.update(one_at_a_time=True, sizes=[], each_mb=2150, start_s=50, memory_mb=2150)
    s.st["desktops"] = [desk(1, name="timesheet-sign-in", memory_mb=2150, **kw)]
    w.show_desktops()


def win_starting(w, s):
    _sandbox(w, s, state="starting", step=0)


def win_running(w, s):
    _sandbox(w, s, state="running", step=3, doing="Click “Sign in”")


def win_closed(w, s):
    _sandbox(w, s, state="error", step=3, window_closed=True, error="Sandbox window closed")


PAGES = {  # board -> [(frame index, page name, setup)]
    "DesktopsWindows": [(0, "Windows: starting", win_starting), (1, "Windows: running", win_running),
                        (2, "Windows: window closed", win_closed)],
    "Desktops": [(0, "Desktops grid", grid), (1, "Desktops grid", grid)],
    "DesktopFocus": [(0, "Focus view", focus), (1, "Focus view (taking over)", takeover)],
    "ScriptsPage": [(0, "Scripts list", scripts), (1, "One script", one_script), (2, "Scripts list", scripts),
                    (3, "One script", one_script)],
    "FailurePage": [(0, "Failure page", failure_here), (1, "Failure page (on a desktop)", failure_desktop)],
}


# -- edge panel states (PanelModern board) ------------------------------------------------------
NOW = time.time()
P_SCRIPTS = [{"name": "export-weekly-report", "path": "/s/export-weekly-report.yaml"},
             {"name": "timesheet-sign-in", "path": "/s/timesheet-sign-in.yaml"},
             {"name": "rename-screenshots", "path": "/s/rename-screenshots.yaml"},
             {"name": "backup-notes", "path": "/s/backup-notes.yaml"}]
P_JOBS_DONE = [{"state": "done", "kind": "play", "params": {"path": "/s/rename-screenshots.yaml"}, "finished": NOW - 120,
                "log": []}]
P_RUN = {"state": "running", "kind": "play", "params": {"path": "/s/export-weekly-report.yaml"}, "finished": None,
         "log": ["4/12 type: the file name"]}
P_REC = {"name": "new script", "since": NOW - 42, "count": 4,
         "steps": [{"verb": "Click", "text": "“Timesheets” in the dock", "crop": ""},
                   {"verb": "Click", "text": "the Password field", "crop": ""},
                   {"verb": "Type", "text": "•••••••• (hidden)", "crop": ""}, {"verb": "Click", "text": "“Connect”", "crop": ""}]}
PANEL = {   # frame index on the board -> (state, status, jobs, scripts)
    0: ("First run", {}, [], []),
    1: ("Ready", {}, P_JOBS_DONE, P_SCRIPTS),
    2: ("Running", {}, [P_RUN, *P_JOBS_DONE], P_SCRIPTS),
    3: ("Recording", {"recording": P_REC}, [], P_SCRIPTS),
    4: ("Recording, paused", {"recording": {**P_REC, "paused": True}}, [], P_SCRIPTS),
}


def regions_of(top):
    from PySide6.QtWidgets import QWidget
    out = []
    for ch in [top, *top.findChildren(QWidget)]:
        n = ch.objectName()
        if not n or n.startswith(("_", "qt_")) or not ch.isVisibleTo(top) or ch.width() == 0:
            continue
        p = ch.mapTo(top, ch.rect().topLeft()) if ch is not top else ch.rect().topLeft()
        out.append({"name": n, "x": p.x(), "y": p.y(), "w": ch.width(), "h": ch.height()})
    return out


def pixels(widget):
    from PySide6.QtGui import QImage
    img = widget.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    arr = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return arr[:, :img.width(), :3].copy()


def panel_frame(qa, theme, idx, tmp: Path):
    from pathlib import Path as P
    from jander.ui import panel as PM
    from jander.ui.drawing import colours
    _, status, jobs, scripts = PANEL[idx]
    seen = tmp / "hint-seen"
    PM.hint_seen_path = lambda: seen                       # the tip shows on first run only
    p = PM.build_panel(colours(theme), "left", "Ctrl+Alt+End", lambda *a, **k: None, P("/nonexistent"), theme,
                       open_window=lambda: None)
    p.update_status(status, jobs, scripts)
    p.show(); qa.processEvents(); p.adjustSize(); qa.processEvents()
    img, regs = pixels(p), regions_of(p)
    QUALITY[-1:] = [quality.check(p)]
    p.hide(); p.deleteLater(); qa.processEvents()
    return img, regs


# -- app side -----------------------------------------------------------------------------
def app():
    # one 1920 x 1080 screen, as the boards draw (edge strips are as tall as the screen)
    import tempfile
    cfg = Path(tempfile.gettempdir()) / "jander-fidelity-screen.json"
    cfg.write_text(json.dumps({"screens": [{"name": "fidelity", "x": 0, "y": 0, "width": 1920, "height": 1080,
                                            "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}))
    # Qt splits platform options at ":", so a Windows drive letter would break configfile=; use its default screen there
    os.environ["QT_QPA_PLATFORM"] = "offscreen" if os.name == "nt" else f"offscreen:configfile={cfg}"
    from PySide6.QtGui import QFont, QFontDatabase
    from PySide6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    for f in sorted((ROOT / "src/jander/ui/fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    font = QFont("Inter Variable"); font.setPixelSize(14); font.setLetterSpacing(QFont.AbsoluteSpacing, 0.16); a.setFont(font)
    from jander.ui.weights import install
    install(a)
    return a


def app_window(qa, theme, os_, setup, size):
    """The main window offscreen in one board state (``os_`` picks the GNOME or Windows frame)."""
    from jander.ui.window import build_window
    s = _svc()
    real = sys.platform
    sys.platform = "win32" if os_ == "windows" else "linux"
    try:
        w = build_window(theme, "Ctrl+Alt+End", s, lambda: [{"name": "timesheet-sign-in", "path": "/s/timesheet-sign-in.yaml"}])
    finally:
        sys.platform = real
    w.resize(*size); w.show(); qa.processEvents()
    setup(w, s)
    for _ in range(3):
        w.refresh(); qa.processEvents()
    return w


def app_frame(qa, theme, os_, setup, size):
    from PySide6.QtWidgets import QWidget
    w = app_window(qa, theme, os_, setup, size)
    from PySide6.QtGui import QImage
    img = w.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    ptr = img.constBits()
    arr = np.frombuffer(ptr, np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width(), :3].copy()
    regions = []
    for ch in [w, *w.findChildren(QWidget)]:
        n = ch.objectName()
        if not n or n.startswith(("_", "qt_")) or not ch.isVisibleTo(w) or ch.width() == 0:
            continue
        p = ch.mapTo(w, ch.rect().topLeft()) if ch is not w else ch.rect().topLeft()
        regions.append({"name": n, "x": p.x(), "y": p.y(), "w": ch.width(), "h": ch.height()})
    QUALITY[-1:] = [quality.check(w)]
    w.close(); w.deleteLater(); qa.processEvents()
    return arr, regions


# -- comparing ----------------------------------------------------------------------------
def oklab(bgr):
    rgb = np.asarray(bgr[::-1], float) / 255
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
    return m2 @ np.cbrt(m1 @ lin)


def oklab_many(bgr):
    """OKLab of an (..., 3) BGR array."""
    rgb = np.asarray(bgr, float)[..., ::-1] / 255
    lin_ = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
    return np.cbrt(lin_ @ m1.T) @ m2.T


def de(c1, c2):
    """OKLab colour difference x100 (99 when either side has no colour)."""
    if c1 is None or c2 is None:
        return 99.0
    return 100 * float(np.linalg.norm(oklab(c1) - oklab(c2)))


def _box(img, r):
    x0, y0 = max(0, int(round(r["x"]))), max(0, int(round(r["y"])))
    x1, y1 = min(img.shape[1], int(round(r["x"] + r["w"]))), min(img.shape[0], int(round(r["y"] + r["h"])))
    return x0, y0, x1, y1


def _mode(px):
    vals, counts = np.unique(px.reshape(-1, 3) // 4, axis=0, return_counts=True)
    return vals[counts.argmax()] * 4 + 2


def main_colour(img, r):
    """The region's own background: the most common colour of a 3 px ring just inside its edge (so live
    pictures and text inside don't count)."""
    x0, y0, x1, y1 = _box(img, r)
    crop = img[y0 + 1:y1 - 1, x0 + 1:x1 - 1]
    if crop.size == 0:
        return None
    t = 3
    ring = np.concatenate([crop[:t].reshape(-1, 3), crop[-t:].reshape(-1, 3), crop[:, :t].reshape(-1, 3), crop[:, -t:].reshape(-1, 3)])
    return _mode(ring)


EDGE_DE = 8                       # a border line differs this much from both the inside and the outside


def _line(img, box, side, off):
    """The middle half of one side of a box, ``off`` px inwards (negative: outside)."""
    x0, y0, x1, y1 = box
    H, W = img.shape[:2]
    mx, my = slice(x0 + (x1 - x0) // 4, x1 - (x1 - x0) // 4), slice(y0 + (y1 - y0) // 4, y1 - (y1 - y0) // 4)
    y = {"top": y0 + off, "bottom": y1 - 1 - off}.get(side)
    x = {"left": x0 + off, "right": x1 - 1 - off}.get(side)
    if y is not None:
        return img[y, mx] if 0 <= y < H else None
    return img[my, x] if 0 <= x < W else None


def edge_colour(img, r, bg):
    """The region's border colour, or None when it has none: on each side, the line within 2 px of the
    box edge (boxes and painted borders can differ by a pixel) that differs most from both the outside and
    the region's background. Corners are left out (rounded corners blend)."""
    if bg is None:
        return None
    box = _box(img, r)
    if box[2] - box[0] < 8 or box[3] - box[1] < 8:
        return None
    found = []
    for side in ("top", "bottom", "left", "right"):
        out = _line(img, box, side, -4)
        if out is None or not len(out):
            continue
        o = _mode(out)
        best = None
        for off in range(-2, 3):
            ln = _line(img, box, side, off)
            if ln is None or not len(ln):
                continue
            m = _mode(ln)
            if (ln // 4 == (m - 2) // 4).all(-1).mean() < 0.6:       # not one even line
                continue
            sep = min(de(m, o), de(m, bg))
            if sep > EDGE_DE and (best is None or sep > best[0]):
                best = (sep, m)
        if best:
            found.append(best[1])
    if not found:
        return None
    return np.median(np.array(found), axis=0)


def edge_de(eb, bb, ea, ba):
    """Border colour difference; a border on one side only counts against the other side's background."""
    if eb is None and ea is None:
        return 0.0
    return de(eb if eb is not None else bb, ea if ea is not None else ba)


INK_MAX_H = 48                    # text colour is checked on one-line regions (labels, buttons, chips)
INK_DE, INK_MIN = 20, 12          # a pixel is ink when this far from the background; fewer pixels = no ink


def ink_colour(img, r, bg):
    """The colour of the region's text or icon: the median of the strongest quarter of its ink pixels
    (glyph cores, not their anti-aliased edges). None when the region has no ink."""
    if bg is None:
        return None
    x0, y0, x1, y1 = _box(img, r)
    crop = img[y0 + 1:y1 - 1, x0 + 1:x1 - 1].reshape(-1, 3)
    if not len(crop):
        return None
    d = 100 * np.linalg.norm(oklab_many(crop) - oklab(bg), axis=-1)
    on = d > INK_DE
    if on.sum() < INK_MIN:
        return None
    px, d = crop[on], d[on]
    return np.median(px[d >= np.percentile(d, 75)], axis=0)


def lin(v, full, none):
    return float(np.clip(1 - (v - full) / (none - full), 0, 1))


def tolerance(size):
    """Full-marks and zero-marks offsets (px) along one axis of a region ``size`` px long: 10 % and 50 % of
    it, within 1-4 px and 6-24 px. A 12 px icon 6 px off is broken; a 400 px panel keeps 4 px / 24 px."""
    return min(4.0, max(1.0, 0.1 * size)), min(24.0, max(6.0, 0.5 * size))


BOTTOM = {"window-stop-key"}                  # sits at the window's foot: compare from the bottom edge
PENALTY = quality.PENALTY
GATE = 90


def with_quality(res):
    """A page scores no more than its cap: 100 - PENALTY per quality issue (quality.py, defects the board
    shares still count) and per broken or missing region (compare())."""
    issues = QUALITY[-1]
    defects = res.get("defects", [])
    q = quality.cap([*issues, *defects])
    return {**res, "match": res["score"], "quality": q, "issues": issues, "score": min(res["score"], q)}


def passes(score) -> bool:
    """The gate, on the unrounded score: 89.6 fails."""
    return score >= GATE


def shown(score) -> str:
    """A score for a table, never rounded up across the gate (89.96 shows as 89.9)."""
    return f"{np.floor(score * 10) / 10:g}"


def _inside(a, b):
    return (a is not b and a["x"] >= b["x"] - 0.5 and a["y"] >= b["y"] - 0.5
            and a["x"] + a["w"] <= b["x"] + b["w"] + 0.5 and a["y"] + a["h"] <= b["y"] + b["h"] + 0.5)


def compare(board_img, board_regs, app_img, app_regs):
    b = [r for r in board_regs if r["name"] not in SKIP]
    a = [r for r in app_regs[1:] if r["name"] not in SKIP]        # [0] is the frame itself
    dh = board_img.shape[0] - app_img.shape[0]          # the app can't shrink below its minimum height
    if dh:
        a = [{**r, "y": r["y"] + dh, "_y": r["y"]} if r["name"] in BOTTOM else r for r in a]
    names_b = {r["name"] for r in b}
    used, pairs, missing = set(), [], []
    for r in b:
        cands = [(abs(x["x"] - r["x"]) + abs(x["y"] - r["y"]), i) for i, x in enumerate(a)
                 if x["name"] == r["name"] and i not in used]
        if not cands:
            missing.append(r["name"]); continue
        _, i = min(cands); used.add(i); pairs.append((r, a[i]))
    extras = sorted({x["name"] for x in a if x["name"] not in names_b})
    structure = len(pairs) / max(1, len(b) + len(extras))
    defects = [{"check": "missing", "name": n} for n in missing]
    lay, sty, worst = [], [], []
    for r, x in pairs:
        xa = {**x, "y": x.get("_y", x["y"])}
        dx = max(abs(r["x"] - x["x"]), abs(r["w"] - x["w"]))
        dy = max(abs(r["y"] - x["y"]), abs(r["h"] - x["h"]))
        ls = min(lin(dx, *tolerance(r["w"])), lin(dy, *tolerance(r["h"]))); lay.append(ls)
        if r["name"] in PICTURES:                      # a live picture inside: no colour check
            colours = {"bg": 0.0, "edge": 0.0, "ink": 0.0}
        else:
            cb, ca = main_colour(board_img, r), main_colour(app_img, xa)
            colours = {"bg": de(cb, ca), "edge": edge_de(edge_colour(board_img, r, cb), cb, edge_colour(app_img, xa, ca), ca)}
            # text colour on one-line leaf regions only: text inside a container belongs to its children, and
            # taller regions hold the boards' made-up content (pictures, rows of sample data)
            leaf = r["h"] <= INK_MAX_H and not any(_inside(o, r) for o in b)
            ib, ia = (ink_colour(board_img, r, cb), ink_colour(app_img, xa, ca)) if leaf else (None, None)
            if ib is not None or ia is not None:           # text on one side only: its colour against no text
                colours["ink"] = de(ib if ib is not None else cb, ia if ia is not None else ca)
        marks = {k: lin(v, 3, 15) if k == "ink" else lin(v, 2, 12) for k, v in colours.items()}
        ss = min(marks.values()); sty.append(ss)
        if ls == 0 or ss == 0:
            why = [f"{max(dx, dy):.0f} px off"] if ls == 0 else []
            why += [f"{k} colour dE {v:.0f}" for k, v in colours.items() if marks[k] == 0]
            defects.append({"check": "region", "name": r["name"], "why": ", ".join(why)})
        if ls < 1 or ss < 1:
            worst.append({"name": r["name"], "off_px": round(max(dx, dy)), "dE": round(max(colours.values()), 1),
                          "dE_by": {k: round(v, 1) for k, v in colours.items()},
                          "board": [round(r[k]) for k in "xywh"], "app": [x[k] for k in "xywh"]})
    layout = sum(lay) / len(lay) if lay else 0
    style = sum(sty) / len(sty) if sty else 0
    total = WEIGHTS[0] * structure + WEIGHTS[1] * layout + WEIGHTS[2] * style
    worst.sort(key=lambda w: (-w["off_px"], -w["dE"]))
    return {"score": 100 * total, "structure": round(100 * structure), "layout": round(100 * layout),
            "style": round(100 * style), "missing": missing, "extras": extras, "worst": worst, "defects": defects}


def run(themes, out: Path, boards=None):
    from render import dump
    qa = app()
    rows = []
    for board, frames in PAGES.items():
        if boards and board not in boards:
            continue
        for theme in themes:
            bf = dump(ROOT / f"design/mockups/{board}.dc.html", theme, out / board / theme)
            for idx, page, setup in frames:
                f = bf[idx]
                bimg = cv2.imread(str(out / board / theme / f"frame-{idx}.png"))
                regs = [dict(r) for r in f["regions"]]
                top = next((r["h"] for r in regs if r["name"] == "titlebar"), 0)
                if top:                                    # Windows draws its own title bar
                    bimg = bimg[int(round(top)):]
                    for r in regs:
                        r["y"] -= top
                size = (int(f["w"]), int(f["h"] - top))
                aimg, aregs = app_frame(qa, theme, f["os"], setup, size)
                cv2.imwrite(str(out / board / theme / f"app-{idx}.png"), aimg)
                res = with_quality(compare(bimg, regs, aimg, aregs))
                rows.append({"board": board, "frame": idx, "page": page, "os": f["os"], "theme": theme, **res})
    if not boards or "PanelModern" in boards:
        for theme in themes:
            bf = dump(ROOT / "design/mockups/PanelModern.dc.html", theme, out / "PanelModern" / theme, "edge-panel")
            for idx, (state, *_r) in PANEL.items():
                f = bf[idx]
                bimg = cv2.imread(str(out / "PanelModern" / theme / f"frame-{idx}.png"))
                aimg, aregs = panel_frame(qa, theme, idx, out / "PanelModern" / theme)
                cv2.imwrite(str(out / "PanelModern" / theme / f"app-{idx}.png"), aimg)
                res = with_quality(compare(bimg, [dict(r) for r in f["regions"]], aimg, aregs))
                rows.append({"board": "PanelModern", "frame": idx, "page": f"Edge panel: {state}", "os": "both",
                             "theme": theme, **res})
    if not boards or "ProtectedApps" in boards:
        rows += protected_rows(qa, themes, out)
    (out / "scores.json").write_text(json.dumps(rows, indent=1))
    return rows


# -- protected apps window (ProtectedApps board, approved 2026-12-12) -------------------------------
PROTECTED_LIST = "wakfu\ndofus\nsteamapps/common\neasyanticheat\nbattleye\n"


def protected_frame(qa, theme, kind: str, tmp: Path):
    """kind: "on" (switch on, caution), "off" (switch off, warning) or "confirm" (the question)."""
    from jander.ui.protected_window import build_protected_window
    tmp.mkdir(parents=True, exist_ok=True)
    lst, sw = tmp / "protected.txt", tmp / "protection.txt"
    lst.write_text(PROTECTED_LIST)
    sw.write_text("off\n" if kind == "off" else "on\n")
    w = build_protected_window(theme, switch=sw, list_file=lst)
    top = _confirm_dialog(w) if kind == "confirm" else w
    top.show(); qa.processEvents(); top.adjustSize(); qa.processEvents()
    img, regs = pixels(top), regions_of(top)
    QUALITY[-1:] = [quality.check(top)]
    top.close(); w.close()
    return img, regs


def _confirm_dialog(w):
    """The window's confirm dialog, built the way ask() builds it but not run modally."""
    from PySide6.QtWidgets import QDialog
    held = {}
    orig = QDialog.exec
    QDialog.exec = lambda self: held.setdefault("d", self) and 0    # keep the dialog, answer "no"
    try:
        w.ask()
    finally:
        QDialog.exec = orig
    return held["d"]


def protected_rows(qa, themes, out: Path):
    from render import dump
    rows = []
    board = ROOT / "design/mockups/ProtectedApps.dc.html"
    for theme in themes:
        d = out / "ProtectedApps" / theme
        frames = [(f, k) for f, k in zip(dump(board, theme, d / "win", "protected-window"), ("on", "off"))]
        frames += [(f, "confirm") for f in dump(board, theme, d / "dlg", "protected-dialog")]
        for f, kind in frames:
            sub = d / ("dlg" if kind == "confirm" else "win")
            bimg = cv2.imread(str(sub / f"frame-{f['index']}.png"))
            regs = [dict(r) for r in f["regions"]]
            top = next((r["h"] for r in regs if r["name"] == "titlebar"), 0)
            if top:                                   # the desktop draws the title bar
                bimg = bimg[int(round(top)):]
                for r in regs:
                    r["y"] -= top
            aimg, aregs = protected_frame(qa, theme, kind, d / f"app-{kind}")
            cv2.imwrite(str(d / f"app-{kind}.png"), aimg)
            res = with_quality(compare(bimg, regs, aimg, aregs))
            rows.append({"board": "ProtectedApps", "frame": f["index"], "page": f"Protected apps: {kind}", "os": "both",
                         "theme": theme, **res})
    return rows


def table(rows) -> str:
    lines = ["| Page | Frame | Theme | Score | Structure | Layout | Style | Quality |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['page']} | {r['os']} | {r['theme']} | {shown(r['score'])} | {r['structure']} | {r['layout']} | {r['style']} | {r.get('quality', '')} |")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--themes", default="light,dark")
    ap.add_argument("--out", default="/tmp/fid")
    ap.add_argument("--boards", default="")
    a = ap.parse_args()
    rows = run(a.themes.split(","), Path(a.out), [b for b in a.boards.split(",") if b])
    print(table(rows))
    for r in rows:
        if r["missing"] or r["extras"] or r["worst"] or r.get("defects"):
            print(f"\n{r['page']} / {r['os']} / {r['theme']}: missing {r['missing']} extras {r['extras']}")
            for d in r.get("defects", []):
                print("    defect:", d)
            for w in r["worst"][:6]:
                print("   ", w)
