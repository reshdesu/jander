"""The region score's maths (tools/fidelity/score.py), on synthetic pictures: no Qt, no browser.

Each test builds a board and an app that a person would call broken, and checks that the page fails
the 90 gate. Before the 2026-12-18 fix every one of these scored 90 or more (see docs/FIDELITY.md
"Why defects, not only averages")."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "fidelity"))
import score as S  # noqa: E402

BG = (240, 240, 240)          # BGR
FILL = (255, 255, 255)
INK = (40, 40, 40)
EDGE = (200, 200, 200)
W, H = 900, 700


def picture(regs, fill=FILL, ink=INK, edge=EDGE, inked=()):
    img = np.zeros((H, W, 3), np.uint8); img[:] = BG
    for r in regs:
        x, y, w, h = (int(round(r[k])) for k in "xywh")
        img[y:y + h, x:x + w] = r.get("edge", edge)
        img[y + 1:y + h - 1, x + 1:x + w - 1] = r.get("fill", fill)
        if r["name"] in inked:                      # a line of "text": a dark bar in the middle
            cy, cx = y + h // 2, x + w // 2
            img[cy - 3:cy + 3, cx - w // 4:cx + w // 4] = r.get("ink", ink)
    return img


def grid(n, size=(120, 40), step=(150, 90), cols=5):
    return [{"name": f"r{i}", "x": 20 + (i % cols) * step[0], "y": 20 + (i // cols) * step[1],
             "w": size[0], "h": size[1]} for i in range(n)]


def page(board_regs, app_regs, inked=()):
    """The page score as the gate sees it (match, capped by quality; no Qt quality issues here)."""
    S.QUALITY[-1:] = [[]]
    frame = {"name": "jander-window", "x": 0, "y": 0, "w": W, "h": H}
    res = S.compare(picture(board_regs, inked=inked), board_regs,
                    picture(app_regs, inked=inked), [frame, *app_regs])
    return S.with_quality(res)


def test_identical_scores_100():
    regs = grid(10)
    assert page(regs, [dict(r) for r in regs])["score"] == 100


def test_small_nudges_on_big_regions_still_pass():
    regs = grid(10)
    app = [{**r, "x": r["x"] + 2, "w": r["w"] + 1} for r in regs]
    res = page(regs, app)
    assert res["score"] >= 99 and not res.get("defects")


def test_missing_quarter_fails():
    # flaw 1: 3 of 12 regions missing, the rest perfect; was 0.4*0.75 + 0.35 + 0.25 = 90 (pass)
    regs = grid(12)
    res = page(regs, [dict(r) for r in regs[:9]])
    assert res["score"] < 90, res


def test_three_badly_placed_regions_fail_however_good_the_rest():
    # flaw 2: 3 of 12 regions 30 px off, 9 perfect; the average hid them (was 91)
    regs = grid(12)
    app = [{**r, "x": r["x"] + 30} if i < 3 else dict(r) for i, r in enumerate(regs)]
    res = page(regs, app)
    assert res["score"] < 90, res


def test_one_badly_placed_region_costs_a_defect():
    regs = grid(10)
    app = [{**r, "x": r["x"] + 30} if i == 0 else dict(r) for i, r in enumerate(regs)]
    res = page(regs, app)
    assert res["score"] <= 95, res


def test_small_icons_use_tighter_tolerance():
    # flaw 3: three 12 px icons 6 px off. 6 px was nearly full marks (4 px free), but it is half an icon
    regs = grid(7) + [{"name": f"icon{i}", "x": 40 + 30 * i, "y": 600, "w": 12, "h": 12} for i in range(3)]
    app = [{**r, "x": r["x"] + 6} if r["name"].startswith("icon") else dict(r) for r in regs]
    res = page(regs, app)
    assert res["score"] < 90, res


def test_wrong_text_colour_fails():
    # flaw 4a: same backgrounds, text colour wrong in three regions (was 100: only backgrounds counted)
    regs = grid(10)
    app = [{**r, "ink": (40, 40, 220)} if i < 3 else dict(r) for i, r in enumerate(regs)]
    res = page(regs, app, inked={r["name"] for r in regs})
    assert res["score"] < 90, res


def test_wrong_border_colour_fails():
    # flaw 4b: same backgrounds, border colour wrong in three regions
    regs = grid(10)
    app = [{**r, "edge": (60, 60, 230)} if i < 3 else dict(r) for i, r in enumerate(regs)]
    res = page(regs, app)
    assert res["score"] < 90, res


def test_just_below_90_does_not_round_up():
    # flaw 5: a true 89.7 was rounded to 90 and passed. One big region ~9.9 px off: layout 0.706
    regs = [{"name": "panel", "x": 100, "y": 100, "w": 400, "h": 400}]
    app = [{**regs[0], "x": 100 + 9.886}]
    res = page(regs, app)
    assert 89 < res["score"] < 90, res


def test_extra_small_text_shift_is_not_a_colour_defect():
    # anti-aliasing and lighter edges of the same text colour must not count as a different colour
    regs = grid(10)
    app = [{**r, "ink": (52, 52, 52)} for r in regs]
    res = page(regs, app, inked={r["name"] for r in regs})
    assert res["score"] >= 95, res


@pytest.mark.parametrize("size,full,none", [(12, 1.2, 6), (36, 3.6, 18), (48, 4, 24), (900, 4, 24), (4, 1, 6)])
def test_tolerance_scales_with_size(size, full, none):
    assert S.tolerance(size) == pytest.approx((full, none))
