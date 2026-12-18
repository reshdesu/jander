# How jander scores UI fidelity

Every built screen is scored against its approved mockup board, and also on its own design
quality, so it can't pass by copying a flaw the board shares. CI floor: **90** for each page,
in every theme (light, dark, light-hc, dark-hc).

## 1. Region score (`tools/fidelity/score.py`): windows, panel, protected window

The board's regions are elements tagged `data-ui="name"`. The app's regions are Qt widgets whose
`objectName` is the same name (names starting with `_` are internal and ignored).

1. Render the board for one theme (`render.py` → `render_preview.py`, bundled fonts), then dump
   each tagged element's box with Playwright (`board_dump.cjs`).
2. Build the same app state offscreen (`QT_QPA_PLATFORM=offscreen`, one 1920×1080 screen at
   96 dpi), with a stand-in service holding the board's data. Grab it and list the named widgets.
3. Pair the regions by name (nearest box when a name repeats) and score:

| Part | Weight | Measures | Full marks → zero |
|---|---|---|---|
| Structure | 40 % | pairs ÷ (board regions + app-only names) | every region on both sides |
| Layout | 35 % | worst offset per axis: x and width against the region's width, y and height against its height | ≤ 10 % of the size (1-4 px) → ≥ 50 % (6-24 px) |
| Style | 25 % | worst of three colours per pair (OKLab ΔE×100): background, border, text | background and border ≤ 2 → ≥ 12; text ≤ 3 → ≥ 15 |

`match = 0.40·structure + 0.35·layout + 0.25·style`, from 0 to 100.

- **Tolerance scales with size** (`score.tolerance()`): a 12 px icon gets full marks within 1.2 px and
  none at 6 px; a 36 px button 3.6 px and 18 px; anything 48 px or bigger keeps 4 px and 24 px.
- **Background**: the most common colour of a 3 px ring just inside the region's edge.
- **Border**: on each side, the line within 2 px of the box edge that differs most from both the
  outside and the background (corners left out). No such line = no border; a border on one side
  only is compared with the other side's background.
- **Text**: on one-line leaf regions (no tagged region inside, at most 48 px tall), the median of the
  strongest quarter of the ink pixels (glyph cores, not anti-aliased edges). Taller regions hold the
  boards' made-up content (pictures, sample rows), so their text is left to their children.

### Broken regions are defects

An average hides a few badly broken parts among many good ones. So, besides the weighted
average, each of these costs 5 points inside the same cap as the quality checks below:

- a board region missing from the app (`missing`);
- a matched region with **zero** layout marks (off by at least the zero-marks tolerance) or zero
  style marks (`region`, with why: `30 px off`, `edge colour dE 25`, ...).

One broken region limits a page to 95, three to 85. Before 2026-12-18 (averages only) these all
passed 90, and `tests/test_fidelity_math.py` now fails them: 3 of 12 regions missing (was 90),
3 of 12 regions 30 px off (was 91), three 12 px icons 6 px off (was 99), wrong text or border
colour on 3 of 10 regions (was 100), and a true 89.7 that rounded to 90.

The gate reads the **unrounded** score: 89.7 fails. Tables show scores floored to one decimal.

## 2. Design-quality cap (`tools/fidelity/quality.py`), checked on the app alone

| Check | Fails when |
|---|---|
| clip | a label or button is smaller than its text needs (cut off) |
| centre | an icon button's ink centroid is more than 0.3 px off centre across, or 0.75 px up/down (a play triangle has to be optically centred) |
| height | an icon button or joined button group in a bar isn't 36 px |
| contrast | text is below WCAG AA against what's actually behind it (4.5:1; 3:1 for 18 px+, or 14 px+ bold) |

Each defect costs 5 points: `cap = 100 − 5 × defects`, counting these quality defects and the
broken or missing regions above. **Page score = min(match, cap)**, so one defect limits a page to 95
and three limit it to 85. The report lists each defect by name.

## 3. Pixel score (`tools/fidelity/pixels.py`): painted parts

This covers parts drawn as pictures: the edge tab, drag strip and hint, private-desktop setup
cards, dialogs and the tray menu. Each is compared row by row against the board's crop, with
words lined up one by one: **35 % size** match (per axis, same size-scaled tolerance) and **65 % pixels**
match. Floor: 90, on the unrounded score.

## 4. Guard tests

- `tests/test_fidelity_score.py`: the region score is 90+ on every page and theme.
- `tests/test_fidelity_math.py`: the scoring maths on synthetic pictures (no Qt or browser), one
  test per known way an average let real breakage pass.
- `tests/test_fidelity_pixels.py`: the pixel score is 90+.
- `tests/test_icon_centring.py`: icons are centred, and groups line up with lone buttons.
- `tests/test_no_extras.py`: anything the app can show (widget, tooltip, menu, state) must be
  on some board by its `data-ui` name.

## Running it

```bash
NODE_PATH=<dir with playwright> PLAYWRIGHT_BROWSERS_PATH=~/.cache/ms-playwright \
  QT_QPA_PLATFORM=offscreen .venv/bin/python tools/fidelity/score.py \
  --themes light,dark,light-hc,dark-hc --out /tmp/fid
```

It prints a table per page (Score, Structure, Layout, Style, Quality) and the worst regions and
defects. Full results go to `/tmp/fid/scores.json`.

## Rules that make it work

- Mockups come first. The UI is built to the approved board, and region names equal `objectName`s.
- Nothing extra: no widget, tooltip or state that no board shows.
- Fix the app, or fix the board with the person's approval. Never loosen the scorer to pass.
