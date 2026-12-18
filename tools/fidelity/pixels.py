"""Pixel score for the parts that have no regions to measure: the edge tab (painted), the drag strips and
hint, and the private-desktop setup cards (DesktopsSetup, Windows dialog on DesktopsWindows). The tray
menu is drawn by the system, not by jander, so it gets a content check instead (same rows, same words).

Pixel score, per copy on a board and per theme:
  size    35 %: the drawn content's bounding box in both pictures, per axis against score.tolerance() (full marks
                within 10 % of the size, 1-4 px; none at 50 %, 6-24 px)
  pixels  65 %: every pixel that isn't plain background in either picture, compared in OKLab after a
                1 px blur (anti-aliasing differs between Chromium and Qt), with the best alignment within
                3 px: full marks within dE 3, none at dE 15
Parts the app draws see-through (tab corners, strips, hint) are laid over what the board shows behind
that element, so only jander's own pixels count.
The gate (90; 100 for the tray's content check) reads the unrounded score.
usage: .venv/bin/python tools/fidelity/pixels.py [--themes light,dark] [--out /tmp/fidpx]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path[:0] = [str(Path(__file__).parent)]
import score as S

ROOT = S.ROOT
THEME_ORDER = ["dark", "light", "dark-hc", "light-hc"]          # EdgeTab board: one sheet per theme
TAB = {"hidden": ("idle", False, False), "hover": ("idle", True, False), "open": ("idle", False, True),
       "running": ("running",) + (False,) * 2, "done": ("done",) + (False,) * 2,
       "recording": ("recording",) + (False,) * 2, "error": ("error",) + (False,) * 2,
       "paused": ("paused",) + (False,) * 2, "permission": ("permission",) + (False,) * 2,
       "offline": ("offline",) + (False,) * 2}


# -- pictures -------------------------------------------------------------------------------
def grab(widget):
    """(bgr, alpha 0..1) of a widget drawn offscreen."""
    from PySide6.QtGui import QImage
    img = widget.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine() // 4, 4)
    a = a[:, :img.width()].copy()
    return a[..., :3], a[..., 3:4] / 255.0


def over(bgr, alpha, behind):
    h, w = bgr.shape[:2]
    b = np.zeros_like(bgr)
    bh, bw = min(h, behind.shape[0]), min(w, behind.shape[1])
    b[:bh, :bw] = behind[:bh, :bw]
    return (bgr * alpha + b * (1 - alpha)).round().astype(np.uint8)


def lab(img):
    rgb = img[..., ::-1].astype(float) / 255
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                   [0.0883024619, 0.2817188376, 0.6299787005]])
    m2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                   [0.0259040371, 0.7827717662, -0.8086757660]])
    return np.cbrt(lin @ m1.T) @ m2.T


def background(img):
    """The part's own background: its most common colour (a dialog's fill, not its outline)."""
    vals, counts = np.unique(img.reshape(-1, 3) // 4, axis=0, return_counts=True)
    return (vals[counts.argmax()] * 4 + 2).astype(np.uint8)


def ink(img, bg, thr=6.0):
    return 100 * np.linalg.norm(lab(img) - lab(bg[None, None, :]), axis=-1) > thr


def box(mask):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return 0, 0, mask.shape[1], mask.shape[0]
    return xs.min(), ys.min(), xs.max() + 1 - xs.min(), ys.max() + 1 - ys.min()


def bands(mask, gap=4):
    """Rows of content (text lines, buttons, icons): (top, height), merging gaps under ``gap`` px."""
    r = mask.any(1)
    out, start, last = [], None, None
    for y, on in enumerate(r):
        if on:
            if start is None:
                start = y
            elif y - last > gap:
                out.append((start, last + 1 - start)); start = y
            last = y
    if start is not None:
        out.append((start, last + 1 - start))
    return [b for b in out if b[1] > 3] or out        # a 1-3 px line on its own is an edge, a corner or a shadow


def pieces(mask, gap=4):
    """Columns of content in one row (words, icons, buttons): (left, width), split at gaps of ``gap`` px."""
    return [(x, w) for x, w in bands(mask.T, gap)]


def near(src, dst, H, W):
    """Per pixel of ``src``: the smallest OKLab distance to ``dst`` within 1 px (anti-aliasing and
    half-pixel edges differ between Chromium and Qt; a whole pixel off still counts)."""
    big = np.full((H + 2, W + 2, 3), 1e3); big[1:-1, 1:-1] = dst
    return np.min([np.linalg.norm(src - big[dy:dy + H, dx:dx + W], axis=-1) for dy in range(3) for dx in range(3)], axis=0)


def match(lb, la, mb, ma, pad=3):
    """Best mean pixel score of two same-size Lab crops over shifts within ``pad`` px."""
    H, W = mb.shape
    best = (0.0, 0)
    for dy in range(-pad, pad + 1):
        for dx in range(-pad, pad + 1):
            ys = slice(max(0, dy), H + min(0, dy)); yb = slice(max(0, -dy), H + min(0, -dy))
            xs = slice(max(0, dx), W + min(0, dx)); xb = slice(max(0, -dx), W + min(0, -dx))
            B, A = lb[yb, xb], la[ys, xs]
            MB, MA = mb[yb, xb], ma[ys, xs]
            if not (MB.any() or MA.any()):
                continue
            h, w = MB.shape
            de = np.concatenate([100 * near(B, A, h, w)[MB], 100 * near(A, B, h, w)[MA]])
            s = float(np.clip(1 - (de - 3) / 12, 0, 1).mean())
            if s > best[0]:
                best = (s, int((de > 15).sum()))
    return best


def compare(board, app, edge_bg=None):
    """Board and app pictures of one part: size and pixel match (see the module doc). Each row of
    content (a text line, a row of buttons) is lined up on its own, so a 1 px nudge between rows costs
    no more than the layout score's 4 px tolerance would."""
    bg_b = background(board) if edge_bg is None else edge_bg
    bg_a = background(app) if edge_bg is None else edge_bg
    mb_full, ma_full = ink(board, bg_b), ink(app, bg_a)
    bb, ab = box(mb_full), box(ma_full)
    size = min(S.lin(abs(bb[2] - ab[2]), *S.tolerance(bb[2])), S.lin(abs(bb[3] - ab[3]), *S.tolerance(bb[3])))
    blur = lambda im: cv2.GaussianBlur(im, (0, 0), 1.0)
    lb_full, la_full = lab(blur(board)), lab(blur(app))
    # the content boxes, side by side on one width (centred on each other)
    W = max(bb[2], ab[2]) + 8
    def strip(img_lab, mask, bx, bg):
        x0 = bx[0] + bx[2] / 2 - W / 2
        out_l = np.empty((mask.shape[0], W, 3)); out_l[:] = lab(np.asarray(bg, np.uint8)[None, None, :])[0, 0]
        out_m = np.zeros((mask.shape[0], W), bool)
        for x in range(W):
            sx = round(x0 + x)
            if 0 <= sx < mask.shape[1]:
                out_l[:, x] = img_lab[:, sx]; out_m[:, x] = mask[:, sx]
        return out_l, out_m
    lb, mb = strip(lb_full, mb_full, bb, bg_b)
    la, ma = strip(la_full, ma_full, ab, bg_a)
    rb, ra = bands(mb), bands(ma)
    if len(rb) != len(ra) or not rb:          # different rows of content: line the whole part up at once
        rb, ra = [(bb[1], bb[3])], [(ab[1], ab[3])]
    total, weight, bad = 0.0, 0, 0
    for (yb, hb), (ya, ha) in zip(rb, ra):
        h = max(hb, ha) + 6
        cb_l = np.zeros((h, W, 3)); cb_m = np.zeros((h, W), bool)
        ca_l = np.zeros((h, W, 3)); ca_m = np.zeros((h, W), bool)
        cb_l[:] = lb[min(yb, lb.shape[0] - 1), 0]; ca_l[:] = la[min(ya, la.shape[0] - 1), 0]
        for (L, M, y, hh, OL, OM) in ((lb, mb, yb, hb, cb_l, cb_m), (la, ma, ya, ha, ca_l, ca_m)):
            y0 = max(0, y - 3); y1 = min(L.shape[0], y + hh + 3)
            OL[:y1 - y0] = L[y0:y1]; OM[:y1 - y0] = M[y0:y1]
        # within a row, each word or icon on its own (text tracking differs by a fraction of a pixel per
        # letter between Chromium and Qt, which adds up along a line); one block if the pieces differ
        sb, sa = pieces(cb_m), pieces(ca_m)
        if len(sb) != len(sa):
            sb, sa = [(0, W)], [(0, W)]
        for (xb, wb), (xa, wa) in zip(sb, sa):
            w = max(wb, wa) + 6
            def cut(L, M, x, ww):
                ol = np.empty((h, w, 3)); ol[:] = L[0, 0]; om = np.zeros((h, w), bool)
                x0 = max(0, x - 3); x1 = min(W, x + ww + 3)
                ol[:, :x1 - x0] = L[:, x0:x1]; om[:, :x1 - x0] = M[:, x0:x1]
                return ol, om
            pb_l, pb_m = cut(cb_l, cb_m, xb, wb)
            pa_l, pa_m = cut(ca_l, ca_m, xa, wa)
            s, b = match(pb_l, pa_l, pb_m, pa_m)
            n = int(pb_m.sum() + pa_m.sum())
            total += s * n; weight += n; bad += b
    pix = total / weight if weight else 1.0      # different rows were already lined up as one block above
    score = 0.35 * size + 0.65 * pix
    return {"score": 100 * score, "size": round(100 * size), "pixels": round(100 * pix), "bad_px": bad,
            "rows": [len(bands(mb)), len(bands(ma))]}


# -- the app side ---------------------------------------------------------------------------
def ui_for(theme):
    from jander.ui import app as A
    A._reduced_motion = lambda: True              # still pictures: the board's reduced-motion look
    _, ui = A.build(theme, "left", poll=False)
    return ui


def tab_shot(qa, ui, key):
    state, hover, open_ = TAB[key]
    t = ui.tab
    t.set_state(state); t.hover = hover; t.open = open_; t._load(); t.update(); qa.processEvents()
    return grab(t)


def desk(id_, state="running", **kw):
    from test_desktops_ui import desk as d
    return d(id_, state, **kw)


SETUP = {   # (board, element name, copy) -> (page, os, service state, then)
    ("DesktopsSetup", "empty-state", 0): ("Desktops: turned off", "gnome", {"on": False, "ready": False, "reason": "off", "desktops": []}, None),
    ("DesktopsSetup", "empty-state", 1): ("Desktops: mutter missing", "gnome", {"on": True, "ready": False, "reason": "mutter-missing", "desktops": []}, None),
    ("DesktopsSetup", "empty-state", 2): ("Desktops: none open", "gnome", {"on": True, "ready": True, "reason": None, "desktops": []}, None),
    ("DesktopsSetup", "empty-state", 3): ("Desktops: Sandbox off", "windows", {"on": True, "ready": False, "reason": "sandbox-off", "desktops": []}, None),
    ("DesktopsSetup", "empty-state", 4): ("Desktops: Windows Home", "windows", {"on": True, "ready": False, "reason": "windows-home", "desktops": []}, None),
    ("DesktopsSetup", "new-desktop-dialog", 0): ("New desktop dialog", "gnome", {"on": True, "ready": True, "reason": None, "desktops": []}, "dialog"),
    ("DesktopsWindows", "new-desktop-dialog", 0): ("New desktop dialog", "windows",
                                                   {"on": True, "ready": True, "reason": None, "desktops": [], "one_at_a_time": True,
                                                        "sizes": [], "each_mb": 2150, "start_s": 50}, "dialog"),
    ("DesktopsSetup", "desktop-error", 0): ("Desktop didn't start", "gnome", {"on": True, "ready": True, "reason": None}, "error"),
}


def setup_shot(qa, theme, os_, st, then, name, width=None):
    def setup(w, s):
        s.st.update(st)
        if then == "error":
            s.st["desktops"] = [desk(7, "error", failed_start=True, error="mutter quit after 0.4 s (exit code 1)")]
        w.show_desktops(); w.refresh()
        if then == "dialog":
            w.new_dialog()
        elif then == "error":
            w.open_desktop(7)
    w = S.app_window(qa, theme, os_, setup, (240 + 596, 700))     # the board's cards: a 596 px page
    from PySide6.QtWidgets import QWidget
    part = next(c for c in w.findChildren(QWidget) if c.objectName() == name and c.isVisibleTo(w))
    if width and name == "desktop-error":
        # the board shows this page in a 596 px card; the window can't be that narrow, so the reason
        # column is held at the board's width to compare the same wrapping
        part.setFixedWidth(round(width)); w.layout().activate()
    qa.processEvents()
    p = part.mapTo(w, part.rect().topLeft())          # cut from the whole window: the page behind shows through
    img = grab(w)[0][p.y():p.y() + part.height(), p.x():p.x() + part.width()]
    w.close(); w.deleteLater(); qa.processEvents()
    return img


def panel_row_shot(qa, theme, tmp):
    from jander.ui import panel as PM
    from jander.ui.drawing import colours
    PM.hint_seen_path = lambda: tmp / "hint-seen"
    p = PM.build_panel(colours(theme), "left", "Ctrl+Alt+End", lambda *a, **k: None, Path("/nonexistent"), theme,
                       open_window=lambda: None)
    p.update_status({"desktops": {"open": 4, "running": 3, "error": 1}}, [], [])
    p.show(); qa.processEvents(); p.adjustSize(); qa.processEvents()
    q = p.desk.mapTo(p, p.desk.rect().topLeft())
    img = grab(p)[0][q.y():q.y() + p.desk.height(), q.x():q.x() + p.desk.width()]
    p.hide(); p.deleteLater(); qa.processEvents()
    return img


def tray_rows(ui, running):
    ui.jobs = [{"state": "running", "kind": "script", "params": {"path": "/s/timesheet-sign-in.yaml"}}] if running else []
    ui.state = "running" if running else "idle"
    ui.fill_menu()
    rows = [a.text().replace("\t", "") for a in ui.menu.actions() if a.isVisible() and not a.isSeparator()]
    return [r.replace(" ", "") for r in rows]


# -- running ---------------------------------------------------------------------------------
def load(path):
    return cv2.imread(str(path))


def run(themes, out: Path):
    from PySide6.QtCore import QPoint
    from render import elements
    qa = S.app()
    rows = []
    tabs = elements(ROOT / "design/mockups/EdgeTab.dc.html", "light", out / "EdgeTab", ["edge-tab"])["edge-tab"]
    for theme in themes:
        tmp = out / theme; tmp.mkdir(parents=True, exist_ok=True)
        ui = ui_for(theme)
        # edge tab, every state (the 1x copies: one sheet per theme)
        for key in TAB:
            copies = [e for e in tabs if "edge-tab-1x" in e["chain"] and f"edge-tab-state-{key}" in e["chain"]]
            e = copies[THEME_ORDER.index(theme)]
            b = load(out / "EdgeTab" / f"edge-tab-{e['index']}.png")
            behind = load(out / "EdgeTab" / f"edge-tab-{e['index']}-behind.png")
            a = over(*tab_shot(qa, ui, key), behind)
            cv2.imwrite(str(tmp / f"tab-{key}.png"), a)
            rows.append({"page": f"Edge tab: {key}", "os": "both", "theme": theme,
                         **compare(b, a, edge_bg=background(behind))})
        ui.tab.set_state("idle"); ui.tab.hover = ui.tab.open = False; ui.tab._load()
        # dragging the tab: the nearest edge lit, and the hint beside the tab
        d = elements(ROOT / "design/mockups/EdgePanel.dc.html", theme, out / "EdgePanel" / theme,
                     ["edge-drag-target", "edge-drag-hint"], state="dragging", edge="left")
        ui.drag_start(); ui.drag_move(QPoint(160, 549)); qa.processEvents()
        for name, widget in (("edge-drag-target", ui.targets[0]), ("edge-drag-hint", ui.hint)):
            e = d[name][0]
            b = load(out / "EdgePanel" / theme / f"{name}-{e['index']}.png")
            behind = load(out / "EdgePanel" / theme / f"{name}-{e['index']}-behind.png")
            a = over(*grab(widget), behind)
            cv2.imwrite(str(tmp / f"{name}.png"), a)
            if name == "edge-drag-target":     # as long as the screen is tall: compare its two ends and width
                b, a, behind = (np.vstack([im[:100], im[-100:]]) for im in (b, a, behind))
            rows.append({"page": "Drag: nearest edge" if name == "edge-drag-target" else "Drag: hint", "os": "both",
                         "theme": theme, **compare(b, a, edge_bg=background(behind))})
        ui.drop(QPoint(0, 549)); qa.processEvents()
        # setup cards
        boards = {}
        for (board, name, i), (page, os_, st, then) in SETUP.items():
            if board not in boards:
                names = sorted({n for (bb, n, _) in SETUP if bb == board} | ({"panel-desktops-row"} if board == "DesktopsSetup" else set()))
                boards[board] = elements(ROOT / f"design/mockups/{board}.dc.html", theme, out / board / theme, names)
            e = boards[board][name][i]
            b = load(out / board / theme / f"{name}-{e['index']}.png")
            a = setup_shot(qa, theme, os_, st, then, name, e["w"])
            cv2.imwrite(str(tmp / f"{board}-{name}-{i}.png"), a)
            if name == "new-desktop-dialog":          # inside its outline and rounded corners
                b, a = b[3:-3, 3:-3], a[3:-3, 3:-3]
            rows.append({"page": page, "os": os_, "theme": theme, **compare(b, a)})
        e = boards["DesktopsSetup"]["panel-desktops-row"][0]
        b = load(out / "DesktopsSetup" / theme / f"panel-desktops-row-{e['index']}.png")
        a = panel_row_shot(qa, theme, tmp)
        cv2.imwrite(str(tmp / "panel-desktops-row.png"), a)
        rows.append({"page": "Edge panel: Desktops row", "os": "both", "theme": theme,
                     **compare(b[4:-4, 4:-4], a[4:-4, 4:-4])})        # inside its rounded corners
    # tray menu: drawn by the system in its own look, so the same rows and words, once per OS
    menus = elements(ROOT / "design/mockups/TrayMenu.dc.html", "light", out / "TrayMenu", ["tray-menu"])["tray-menu"]
    ui = ui_for("light")
    for e in menus:
        running = any(r["name"] == "tray-menu-stop" for r in e["regions"])
        board = [e["text"].split("\n")[0]] + [r["text"] for r in e["regions"]]
        board = [t.replace("\n", "").replace(" ", "") for t in board]
        app_rows = tray_rows(ui, running)
        same = sum(1 for x, y in zip(board, app_rows) if x == y)
        s = 100 * same / max(len(board), len(app_rows))      # unrounded: 99.6 is not 100
        os_ = "gnome" if e["index"] < 2 else "windows"
        rows.append({"page": f"Tray menu: {'running' if running else 'ready'}", "os": os_, "theme": "system",
                     "score": s, "size": None, "pixels": None, "bad_px": None, "board_rows": board, "app_rows": app_rows})
    (out / "pixel-scores.json").write_text(json.dumps(rows, indent=1))
    return rows


def table(rows) -> str:
    lines = ["| Part | Frame | Theme | Score | Size | Pixels |", "|---|---|---|---|---|---|"]
    for r in rows:
        f = lambda v: "content" if v is None else v
        lines.append(f"| {r['page']} | {r['os']} | {r['theme']} | {S.shown(r['score'])} | {f(r['size'])} | {f(r['pixels'])} |")
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--themes", default="light,dark")
    ap.add_argument("--out", default="/tmp/fidpx")
    a = ap.parse_args()
    t0 = time.time()
    rows = run(a.themes.split(","), Path(a.out))
    print(table(rows))
    print(f"\n{time.time() - t0:.0f} s")
