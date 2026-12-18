# jander spec

What jander is, how it works, and how every feature is done on Ubuntu and Windows. The
phased plan with checkboxes is [PLAN.md](PLAN.md); why things were decided is
[DECISIONS.md](DECISIONS.md). Mockups: https://claude.ai/artifact/MzFtkoMdNhFKJSuPwUesLA

jander is an AutoHotkey-like desktop automation tool that can **see** the screen and act on
it: find a button by its picture or its text, click it, wait for a window, close a popup, type.
It is for GUI work that a command line can't reach.

## Goals

1. Scripts that are readable and editable: a Python API first, and a small YAML step format
   that record-and-replay writes and people can hand-edit.
2. Clicks land exactly where intended, whatever the display scaling, monitor layout or
   pointer acceleration.
3. Never silent. Seeing the screen and driving input on Linux always goes through the
   desktop's own permission dialog (xdg-desktop-portal). A run can reuse a grant the user
   already gave (a restore token), but it never bypasses it.
4. Cross-platform by design: Linux/Wayland first, Windows next.

Project rules: mockups before any UI, KISS, performance and UX together (never one for the
other), both OSes for every feature, works offline. See CLAUDE.md. All logic above the backend is
   pure Python + OpenCV and is tested against saved screenshots, so it runs in CI on both OSes.

Non-goals for v1: jander itself being an LLM agent (agents drive jander through MCP instead), games with anti-cheat, X11.

Stack (decided 2026-12-06): Python core, **PySide6 (Qt)** UI built from the approved mockups,
OpenCV 5.x. Rust only as an optional escape hatch for the Linux PipeWire piece.

## Target architecture (approved 2026-12-07)

Diagram and the 8 decisions: https://claude.ai/artifact/FQ4yLY17Sw1J3W2DcTedy3 (source
`docs/architecture/index.html`). Antivirus review that shaped it:
https://claude.ai/artifact/6M9NRudvjpvvhuoXrBKbPq

- **One jander service per user owns the screen.** The edge panel, CLI, MCP server, hotkeys, CI
  and the scheduler are front doors that send jobs over one local socket (JSON-RPC). The socket is
  the current user's only: a Unix socket with mode 0600, a named pipe with a current-user ACL.
  Only the service opens the portal session, so the user approves once and every front door
  shares the grant. Closing the UI doesn't stop jobs.
- **Starts at login, after asking on first run.** Linux: a systemd user service named
  `app-io.github.reshdesu.jander.service` (tied to `graphical-session.target`), plus a `.desktop`
  file and icon with the same id; the portal reads the app id from the unit name, and every
  jander process also registers it (host Registry portal), so GNOME's dialog says "jander" and
  the screen grant is shared by the service and the CLI. `jander autostart on | off | status`.
  Windows: the MSIX StartupTask (declared, visible in Settings and Task Manager), never a Run key;
  nothing to switch on until jander ships as an MSIX.
- **Job queue and scheduler.** Screen jobs run one at a time per desktop (screen lock); deck
  builds, reports and OCR on saved shots run in parallel.
- **Where screen jobs run.** On the user's desktop when they're idle or away, pausing the moment
  they touch the mouse or keyboard, or right away when asked. Linux may add a hidden desktop (a
  nested headless GNOME session) if the spike proves it. Windows has no hidden desktop (that's the
  hVNC pattern antivirus hunts); a VM or Windows Sandbox the user sets up is the alternative.
- **Runner, targeting, library, outputs** as in the diagram: image match, then OCR, then the
  optional local vision model; scripts, app packs, layouts and templates as plain files; the deck
  builder (python-pptx) and test reports.
- **Guards.** Consent through the portal, stop shortcut always wins, offline unless opted in, MCP
  off by default and local only. Hotkeys via the GlobalShortcuts portal / RegisterHotKey; low-level
  keyboard hooks and evdev reads only while visibly recording. Python scripts and app packs from
  other people are untrusted until the user allows them; YAML packs by default; no double-click
  auto-run. Normal user only: no admin, no injection into other processes, no self-updater.
- **Windows specifics from the antivirus review.** Windows.Graphics.Capture for capture (not GDI
  BitBlt), Windows.Media.Ocr for OCR (Tesseract stays on Linux), llama.cpp bound to 127.0.0.1 and
  downloaded only when used.

### Spike results (2026-12-07, odin and windows-latest)

| Question | Result | What the design does |
| --- | --- | --- |
| Does jander's own input count as "user activity"? | Yes on both. GNOME's idle time (Mutter IdleMonitor) went from 3.7 s to 0.13 s after one portal move; Windows' GetLastInputInfo from 1.6 s to 0.09 s after SendInput. | The runner records every input it sends. Activity within ~150 ms of our own input is ours; anything else, or the pointer not where we left it (cursor metadata / GetCursorPos), is the user, and the job pauses. |
| Can a background process reuse the saved grant? | Yes: a detached process (no terminal) connected in 385 ms with no dialog and both screens. | The portal ties a grant to the caller's app id (taken from its systemd unit / cgroup). The service runs as its own app id (`io.github.reshdesu.jander`, also fixing "An app" in the dialog), so the first service start asks once, then reuses its own grant. |
| Hidden desktop on Linux? | Works. A nested `gnome-shell --headless --virtual-monitor 1920x1080` on its own D-Bus session came up in seconds; Mutter's own RemoteDesktop + ScreenCast API gave a session in 46 ms, 1920x1080 frames, and clicks and typing landed in an app. No portal dialog, because jander owns that whole session. | Use it for scheduled jobs on Linux, but give it its **own home and config folders**: in the spike the app restored the user's own open documents and typing changed one (caught and restored, nothing saved to disk). Apps in the hidden desktop only see files the job is given. |

## The service (first slice, in code)

`src/jander/service/`: `transport` (where it listens and the key), `jobs` (queue), `server`,
`client`. Messages are JSON over `multiprocessing.connection`:

- Linux: Unix socket `$XDG_RUNTIME_DIR/jander-<uid>/service.sock`, folder 0700, socket 0600.
  Windows: named pipe `\\.\pipe\jander-<user hash>-service` (default DACL: user, SYSTEM, admins).
- Both: an HMAC handshake with a random 32-byte key in `service.key` (0600), so reaching the
  endpoint is not enough. Key and socket are removed when the service stops.
- Methods: `ping`, `status`, `submit(kind, params, desktop)`, `jobs`, `job`, `wait`, `cancel`,
  `stop_all`, `shutdown`.
- Screen jobs (`play`, `screen-sleep`) run one at a time per desktop, in order; background jobs
  (`sleep` for now; deck builds and reports later) run on a small thread pool. A job checks for
  cancel between steps; a failing job is recorded and the queue keeps going.
- The screen backend opens on the first screen job and stays open, so the screen-sharing
  approval is shared by every front door.
- "Person is back" pause (`presence.py`): every input jander sends is stamped; if the OS idle
  clock (Mutter IdleMonitor / GetLastInputInfo) was reset more than 150 ms after jander's last
  input, the person did it. A screen job then shows **paused** before its next step and resumes
  after 3 s of quiet. No idle source (hidden desktop) means nobody is there.
- Scheduler (`schedule.py`): one YAML file per schedule in `~/.config/jander/schedules/`
  (Windows `%APPDATA%\jander\schedules`): `job`, `params`, then `at: "08:30"` (or a list) with
  optional `days: [mon, ...]`, or `every: 30m`. The service re-reads the folder every 10 s, so
  editing a file is enough. Runs missed while the computer was off are not replayed; broken
  files are listed by `jander schedules` with the reason.

## Current code (library layer)

The library below is what exists today; the service wraps it.


```
 scripts / CLI / recorder
          │
     Bot (actions)  ── click, wait, exists, type, press, close_popup, read_text
          │
   vision ─ template match (multi-scale), colour checks, OCR (Tesseract, optional)
          │
   Backend (thin)  ── Capture: grab() -> Frame (numpy BGR + geometry)
                      Input:   move_abs, button, scroll, key
          │
 ┌────────┼──────────────────────────┬────────────────────┐
 Portal (Linux)            uinput (Linux)          Windows             Fake
 RemoteDesktop+ScreenCast   input fallback          mss + SendInput     saved screenshots,
 PipeWire frames, input     absolute device         (CI-tested)         records actions
 via Notify* calls
```

### Coordinates

There is one coordinate space everywhere above the backend: **desktop logical pixels**, the
layout GNOME reports (for example HDMI-1 at 0,0 and DP-3 at 1920,0). A `Frame` carries the
monitor rectangles it was captured from and its own pixel scale, so a match found in a frame
maps back to logical desktop coordinates exactly, including fractional scaling where the
captured buffer is larger than the logical size.

### Linux capture and input: one portal session

GNOME 50 offers `org.freedesktop.portal.RemoteDesktop` v2 and `ScreenCast` v5. jander opens
**one RemoteDesktop session with screen cast attached**. The user sees one GNOME dialog that
says exactly what is shared (which monitors, plus keyboard and pointer) and can say no. With
`persist_mode=2` the portal returns a restore token, which jander stores in
`~/.config/jander/portal.json`; later runs pass it so the user isn't asked every time, and the
grant can be revoked in GNOME Settings at any time.

- **Frames**: each shared monitor is a PipeWire stream. jander reads it with GStreamer
  (`pipewiresrc ! videoconvert ! appsink`), keeping the latest frame per stream.
- **Pointer**: `NotifyPointerMotionAbsolute(stream, x, y)` places the pointer at an exact
  position in that monitor's stream coordinates. Absolute motion skips pointer acceleration
  entirely, and stream coordinates are logical pixels, so scaling is handled by the compositor.
- **Buttons, wheel, keys**: `NotifyPointerButton`, `NotifyPointerAxisDiscrete`,
  `NotifyKeyboardKeycode` (Linux evdev keycodes).

Fallback input: a uinput virtual device (via python-evdev). It registers as an **absolute**
pointer (like a tablet), which also avoids acceleration. It needs write access to
`/dev/uinput`; on this machine the user already has it through a systemd `uaccess` ACL, so no
group change or ydotoold service is needed. The portal path is preferred because it asks.

### Windows backend (later, CI from day one)

Capture with `mss` (DXcam later if speed matters). Input with `SendInput` through ctypes,
using `MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK` (absolute, no acceleration) and making
the process per-monitor DPI aware so logical = physical. A GitHub Actions `windows-latest`
runner has a real interactive desktop, so CI can capture, move the pointer and read it back
with `GetCursorPos`.

## Vision

- **Templates**: `cv2.matchTemplate` with `TM_CCOEFF_NORMED`, coarse-to-fine (half-scale pass,
  then confirm at full size) for big searches, optional search region, optional
  scale range (for templates recorded at another scaling), non-maximum suppression for
  `find_all`. Grayscale by default; colour mode when the button only differs by colour.
- **Colours**: `pixel(x, y)` and `color_at(..., tolerance)` for state checks (a green LED, a
  disabled button).
- **Watching an area (built 2026-12-12)**: act when something on screen changes colour or a
  bar fills or empties, instead of looking for a picture. Always an area, never one pixel
  (anti-aliasing, scaling and a passing cursor make one pixel lie); a 1 x 1 box is still allowed.
  - `color_share(box, colour, tolerance)` → share of the box's pixels close to the colour,
    compared in HSV (hue and saturation weigh most), so shading and dark mode still match.
    `wait_color(box, colour, share=0.6)` waits until that share is reached;
    `until="gone"` waits until it drops below.
  - `gauge(box, fill, direction="right")` → how full a straight bar is, 0.0 to 1.0: the
    longest run of fill-coloured columns (rows for vertical bars) from the start edge, so a
    label drawn over the bar doesn't break it. `wait_gauge(box, fill, below=0.5)` or
    `above=`. Round gauges later, if asked for.
  - The box is either screen coordinates or **anchored**: relative to a template match (the
    gauge's label or icon), so it follows the window like clicks do.
  - Same polling, pause and cancel as `wait` (the gate runs each poll); on timeout it raises
    `NotFound` with the box, the share or level seen, and a debug shot with the box drawn.
  - Speed on a 1920 x 1080 frame (odin): share of a 12 x 12 box 0.05 ms, a 300 x 16 bar's share
    0.07 ms and level 0.09 ms; a big 400 x 300 area 1.9 ms. Far below one poll (250 ms).
  - Scripts (quote colours: `#` starts a YAML comment); `optional: true` makes either one an
    "if": skipped when it doesn't happen in time. Agents use `jander_area` (measure now, poll to wait).
    ```yaml
    - wait_color: "#d33"           # the light turned red
      box: 1240,600,12,12
    - wait_gauge: "#3fae49"        # health bar below half, box follows the "HP" label
      anchor: crops/hp-label.png
      box: 50,2,120,12             # from the label's top-left
      below: 0.5
      timeout: 600
    ```
- **Text**: Tesseract through `pytesseract`, optional. `find_text("Save")` returns word boxes
  in desktop coordinates. Needs the `tesseract-ocr` system package.

## Actions (the Bot)

```python
from jander import Bot
bot = Bot.connect()                     # portal on Linux, asks once
bot.click("assets/save.png")            # find then click the centre
bot.wait("assets/done.png", timeout=30) # poll until visible
bot.close_popup("assets/popup_x.png")   # click it if present, no error if not
bot.type("hello\n")
bot.press("ctrl+s")
```

Every action that targets an image takes `region=`, `threshold=`, `timeout=` and an `offset=`
for clicking beside the match. Failures raise `NotFound` with the best score seen and save a
debug screenshot with the search region and best candidate drawn on it.

## Teaching

v1 is **record and replay**. `jander record flow.yaml` watches mouse and keyboard. At each
click it saves a crop around the pointer (a 64x64 patch by default) and the click offset inside
it, and writes a step. On replay each click step finds its crop on screen (so the button can
have moved) and clicks at the same offset. Typing is collected into `type` steps. The YAML is
meant to be edited: change thresholds, add `wait`, delete noise.

The edge panel is the Recorder (record_link.py). While `jander record` runs it sends the steps
captured so far to the service every half second (`recording_sync`: verb, a short text, the crop
path for clicks; typed text only as dots and "(hidden)"), and gets back what the panel asked
for: Pause (captures nothing, keeps watching; the button reads Resume), Undo last step (deletes
its crop too), Stop and save. Ctrl+Alt+End, the recorder's own stop keys, and Stop everything also
stop and save. Without the service, recording works as before and stops with the keys.

Pointer position on Wayland: clients can't read the global pointer position, and no portal lets
an app observe input. The plan (from the stack review) is read-only evdev for button and key
events plus the pointer position from the ScreenCast stream's cursor metadata, cropping from the
frame just before the click. GStreamer's `pipewiresrc` doesn't expose cursor metadata, so this
needs either a small PyO3 module (pipewire-rs) or libpipewire through ctypes. The draft in
`record.py` grabs the mouse instead; it is a stopgap and must not ship (a crash would leave a dead
mouse). Recording stays opt-in and says plainly that it reads keyboard and mouse events.

Later: a point-and-label editor (draw a box on a screenshot, name it), and the local
vision-model fallback described below.
Playwright is a separate optional add-on for web pages, where DOM selectors beat pixels.

## Use cases and workflows (added 2026-12-07)

Everything here works offline (air-gapped, see below) and on both Ubuntu and Windows.

### Screenshots to PowerPoint (flagship)

Record a loop once (open an app, click through it, capture a region or window), then replay it
to collect screenshots. Users put **several screenshots on one slide** in a layout they define:
draw and save slot layouts, or use the placeholders of their own template, and each capture maps
to a named slot. Before export they can reorder and regroup shots. The deck is built with
python-pptx from the user's own template or deck (its masters and layouts), not by driving
PowerPoint, so it works the same on Linux and Windows. Tests render the .pptx with LibreOffice
and compare snapshots in CI, with an occasional check in real PowerPoint.

### Background jobs and scheduling

A background service (`jander daemon`, also usable from the CLI) runs a job queue with a
scheduler, for example five decks scheduled for Monday morning. Jobs that drive the screen run
one at a time: either when the user is idle or away (pausing as soon as the user touches the
mouse or keyboard), or on an isolated hidden desktop (Linux: a headless nested session; Windows: a
separate session or VM, still to be tested). Building the deck from captured shots runs fully in
the background. The queue shows in the edge panel, with notifications when jobs finish or fail.

### Hotkeys

The person's own system-wide shortcuts start jobs. One YAML file per hotkey in the hotkeys folder
(`~/.config/jander/hotkeys/`, Windows `%APPDATA%\jander\hotkeys\`): `keys` (at least one
modifier plus one key, e.g. `ctrl+alt+g`), `job` and `params` like a schedule, optional `desktop`
and `enabled`. The service registers them at start together with the stop shortcut (Windows:
RegisterHotKey; GNOME: one GlobalShortcuts session, so GNOME's dialog lists them all and the person
can change any key). Clashes are reported, never silently dropped: the first file (by name) keeps a
combo, and nothing may take the stop shortcut's. `jander hotkeys` lists them with their state.
Editing them in the UI comes with the edge panel and needs mockups first.

### Quick lookups

A hotkey takes the selected text (or a typed prompt) and opens a Google search, or a new chat on
a chat site such as Gemini, types it and presses Enter. Shipped as ready-made templates.

### App packs: teach jander a tool or website

Users teach jander a desktop tool or website once: label its elements and name its actions
("search product", "download image"). The pack is reusable and shareable, and scripts can loop
over a data list (for example search each product, then download all its images), or automate
analysis in a UI tool. Website automation respects the site's terms and rate limits.

### Visual testing

Visual tests for desktop apps (a key niche, where browser tools can't reach) and for websites (a
complement to Playwright): assertions on what is on screen, failure screenshots, a CI mode with
a pass/fail exit code, and agent-driven runs through MCP.

### Working with agents

Current agentic workflows (computer-use and browser agents, MCP tools) are a main audience:
agents call jander over MCP for deterministic image and text targets, saved scripts, app packs,
test runs and deck building, instead of reasoning over raw screenshots for every click.

### To research

A demand and market review: who needs screenshot decks, desktop visual testing and app packs,
how current agent workflows (computer use, browser agents, MCP) handle these today, and where
jander complements them.

## Private desktops (built 2026-12-10, Linux)

Invisible screens where jander runs a script while the person keeps working (boards Desktops,
DesktopFocus, DesktopsSetup). Opt-in (`~/.config/jander/desktops.json`), off by default, offline.

- **Linux:** `backends/mutter.py`. Each desktop is `mutter --headless --no-x11 --virtual-monitor WxH`
  on its own `dbus-daemon`, driven by Mutter's own RemoteDesktop + ScreenCast API (no portal
  dialog: jander owns that session; the person's screen and input are never touched). Frames
  come over the person's PipeWire (needs WirePlumber to link the stream), input is absolute in
  stream pixels, apps started by a `launch:` step get a throwaway home that is deleted on close.
  Needs the `mutter` binary; jander never installs it (the page shows the command).
- **Service:** `desktops.py`, one thread per desktop. Methods `desktops`, `desktops_on`,
  `desktop_new|pause|resume|close|take_over|give_back|frame|input`. One run = one desktop; it stays
  after the run until closed. Stop (and Stop everything) ends the script and closes the desktop.
  No "user is back" pause inside a private desktop (nobody uses it), only the person's Pause.
- **Previews:** the window asks the service for JPEGs on its own thread and connection: tiles
  480 x 270 at 2 fps, the open desktop 960 x 540 at full rate, nothing while the window is hidden.
  One path for both OSes.
- **Take over:** pauses the script; mouse and keys over the live view go to the desktop (evdev
  codes, so the person's layout just works). Ctrl+Alt lets go; a click on the view takes them
  again; Give back to jander resumes from the same step.
- **Measured (headless container, software rendering):** 0.42 s from start to first frame, 52 fps
  while the pointer moves, 50 fps in the focus view through the service, 1.9 ms per tile frame,
  about 500 MB per desktop with gnome-calculator open (mutter alone ~265 MB on odin).
- **Windows:** Windows Sandbox, one at a time (person, 2026-12-10). Spike `spikes/windows-sandbox`,
  five runs in the Win 11 VM (2026-12-10):
  - Start 10.5 to 15 s, stop 1.3 s. A user session exists only after `wsb connect` (+21 to 30 s);
    before that `exec -r ExistingLogin` fails with 0x80070520.
  - jander's helper runs inside from mapped folders (host Python at the same path + PYTHONPATH,
    read-only; the venv launcher doesn't work there), started with PowerShell Start-Process; up in 15 s.
    The host reaches it over TCP after a System-run firewall rule for its port.
  - Frames 50 to 95 ms round trip at 960 x 540 (grab inside 30 to 60 ms); typing lands. Both keep
    working with the Sandbox window **minimized**. With the window **closed** the session is
    disconnected: BitBlt and SendInput fail; `tscon` to console doesn't help (no console session).
  - The Sandbox screen is the size of its window (1008 x 599 by default) and didn't follow a resize.
  - Memory about 2.1 GB per Sandbox (Linux desktop ~0.5 GB). Notepad isn't in the image.
- **Windows, built (2026-12-11, DesktopsWindows board approved):** `backends/sandbox.py`
  `SandboxDesktop`: `wsb start` with the host Python, jander and its site-packages mapped read-only
  at the same paths plus a work folder (`C:\gk`); System-run firewall rule; `wsb connect` opens the
  Sandbox window (its session) and jander minimizes it right away without stealing focus; the helper
  `jander.sandbox_agent` starts hidden in that session and serves PNG frames and input over TCP
  (every connection must first send a random per-desktop token that the host writes into its own work
  folder; without it the agent hangs up, and it won't listen at all without a token) (preview polled at 4 fps; `grab()` always fresh). A helper error on capture or input means the window
  was closed: `SandboxClosed`, the desktop shows "Its Windows Sandbox window was closed" with **Start
  again from step N** (`reconnect()` runs `wsb connect` again, restarts the helper if needed) and
  **Close**. `Desktops` on Windows: one at a time (New desktop off, info note), no screen size in the
  dialog, cost "about 2.1 GB and about 50 s". Take over maps Windows scan codes to the same key codes.
  Tests: `tests/test_sandbox.py` (stand-in `wsb`, real helper over localhost, any OS).

## Scripts and Failure pages (built 2026-12-10)

The jander window's other section (boards ScriptsPage, FailurePage). The panel's open button lands
on Desktops while any are open, else on Scripts.

- **Last runs:** `jander/runs.py` keeps one JSON file per script under `<config>/runs` with its
  last run (running, done, error, idle) and where it ran (this screen or "Desktop N"). The
  service writes it from `play` jobs and private desktops; a record from a service that died reads
  as idle.
- **Failures:** a step that can't find its picture keeps the unmarked screen (`<key>-seen.png`),
  the best match's box and score, the threshold and the wait. The page shows the picture it
  wanted, what it saw with the best guess outlined, likely reasons and four fixes.
- **Fixes** change the YAML and keep the old text for Ctrl+Z: use what's there now (retake the
  picture at the box, saved as `<name>-new.png`), find it by its text (`click_text`, only with OCR
  and a click step), be less exact (threshold down to at most 70%, never below 50%), make it optional.
  Run again from step N skips the steps before it (`Script.run(start=)`); on a private desktop
  that is still open it runs there (`desktop_rerun`).
- **Words:** OCR (optional) names a picture by its text ("Connect"); without OCR it uses the file
  name unless that is just a number. Recorded scripts store `screen: [w, h]`.
- **Windows:** same code; runs live under `%APPDATA%\jander\runs`, Edit as text uses the
  default app (`os.startfile`). Covered by the offscreen UI tests on `windows-latest`.

## Both platforms, every feature

Everything in this document ships on Ubuntu (GNOME Wayland) and Windows. How each feature is
done, and how Windows is tested:

| Feature | Linux | Windows | Windows testing |
| --- | --- | --- | --- |
| Capture and input | One portal session (RemoteDesktop + ScreenCast), restore token | mss (DXcam later) + SendInput, per-monitor DPI aware | Live in CI on `windows-latest` (already running) |
| Edge panel and tab indicator | Qt under XWayland, override-redirect window | Same Qt code; topmost no-activate tool window, alpha-1 hover strip | CI: SendInput to the edge, screenshots of hidden/open; VM checklist per release |
| Theme, type, high contrast | tokens.json; follows GNOME dark style and reduce-animations | Same tokens; follows Windows dark mode, contrast themes and animation setting | Screenshots of each theme in CI, compared with the mockups (fidelity score) |
| Recorder | evdev read only + real pointer from ScreenCast cursor metadata (`pw_cursor` helper); grabs nothing | Low-level hooks while recording | CI plays the user on a test window; replay finds every crop |
| Stop shortcut (default Ctrl+Alt+End) | GlobalShortcuts portal (GNOME asks once, person can change the key) | RegisterHotKey | CI: send the hotkey during a run, assert it stops within 100 ms |
| Local vision fallback | llama.cpp server (CUDA/Vulkan/CPU) | llama.cpp server (CUDA/Vulkan/CPU) | CI on CPU with the smallest model and a saved screenshot |
| Offline mode | No network calls; offline model import | Same | CI job with networking disabled on both OSes |
| MCP server | `jander mcp` over stdio, portal session | Same over stdio | CI: MCP client runs screenshot/find/click against the live desktop |
| Signed, clean packages | Flathub and a .deb | SignPath-signed MSIX on GitHub Releases + winget, no one-file packer | CI: Defender scan and signature check of every PE; VM test with Smart App Control on |

## Edge panel (the always-reachable UI)

Instead of a floating window, jander lives in a panel that hides at a screen edge. Hidden,
only a small arrow tab shows. Resting the pointer on the tab for 150 ms, or clicking it, slides
the panel out in 200 ms with an ease-out; it slides back 350 ms after the pointer leaves. An
invisible strip a few pixels wider than the tab (28 x 74 px around it, on the edge) counts as the
tab, so it is easy to hit. The rest of the edge does nothing: sidebars, scrollbars and window
resizing live there too (changed 2026-12-08 from a whole-edge trigger, after accidental opens). The tab rides on the panel's free side, so it can
always be grabbed. Dragging it moves the panel to any outer edge (left, right, top, bottom) of
any monitor; it snaps to the nearest real edge (never the seam between two monitors) and
remembers the spot. Left is the default. Built so far (2026-12-10): left and right edges, remembered in `edge` in the config folder; top and bottom come next. Sizes and contents come from the mockups (EdgePanel
board): 320 x 600 px on a side edge, 560 x 320 px at the top or bottom.

The tab (20 x 58 px with a 15 px owl, chosen 2026-12-09: the 16 x 46 design shown 1.25x; drawn once in `design/mockups/edgetab_spec.py`)
has two fixed slots: the chevron sits in the lower slot in every state, so it never moves, and
the upper slot shows the owl or a status symbol (see "Owl states" below). Live states also
run a light around the tab's 1 px outline (`border-strong`), 2 s per lap: green while running,
red while recording, amber while something needs a look. Hover changes colour only, never size.
With reduced motion (GNOME `enable-animations`, Windows client-area animation) there is no
slide and the sweep becomes a still ring in the same colour.

## Owl states (one icon family for the whole app)

Decided 2026-12-07. Every place that shows jander's state uses the same owl from `assets/`,
never a new drawing: full face (face line, wing swooshes) at 48 px and up, the simplified owl
(outline, eyes, beak) below 48 px. A state changes the owl in only two ways, so it stays
recognisable: the owl's colour, or one symbol at its top-right ear (where it goes depends on size,
see "Symbol placement" below). State is
never colour alone; each state also has its own shape and its own word.

| State | Owl | Symbol | Word | When |
|---|---|---|---|---|
| Idle | grey (`text-2`); full colour logo where the brand shows | none | Ready | nothing running |
| Running | green (`success-text`) | none (the tab adds the green sweep) | Running | a job is on screen or in the background |
| Paused | grey | pause bars | Paused: you're using the computer | a screen job waits for 3 s of quiet after the person moved the mouse or typed |
| Waiting for permission | grey | small key | Needs your OK | the portal or Windows is waiting for the person's yes (screen sharing, input); never silent |
| Recording | grey | REC: red dot in viewfinder corners | Recording | the person is teaching jander |
| Done | grey | green tick | Done | a run finished; stays until hovered or opened, not on a timer |
| Needs a look | amber (`warning-text`) | tilted "!" in the same amber | Needs a look | a step failed or a target wasn't found |
| Offline | asleep: grey outline, eyes closed, beak kept | none | Service not running | the background service isn't reachable |

Rules:
- One symbol at a time, in one spot. Priority when several apply: Needs a look, Waiting for
  permission, Recording, Paused, Running, Done, Idle.
- Recording and errors win over a running job; the job's own detail lives in the panel.
- No info, play or sound-wave badges: jander records clicks and keys, not audio, and a play
  symbol clashes with the Run button.
- Where each size is used: edge tab 10 px slot (symbol replaces the owl except for Needs a look,
  which keeps the owl); tray 16-24 px (simplified owl plus corner badge); notifications 48 px (full
  face plus corner badge); empty and Failure screens 96 px and up (full face; Needs a look may use the
  surprised face there).
- **Symbol placement (decided 2026-12-08, changed the same day):** at every size the symbol is a
  **corner badge** on the owl's top-right ear, with a 1 px cut-out around it, so the owl stays full
  size and keeps about 90% of the slot. One pattern, no speech bubble (the bubble shrank the owl to
  64%). A bubble may come back only as a touch on big empty or Failure screens, mocked up first. The edge tab shows the same icon,
  12 px, in its upper slot in every state (approved 2026-12-09; `assets/tab/`), plus the sweep.
- **Tray menu (approved 2026-12-09):** click the owl: a state line, Open panel, Stop everything
  (only while something runs), Quit jander (stops any script and the service, closes the owl and
  the tab; autostart brings jander back at the next login).
- The Owl states board in the mockups is the drawing of record; build to it.
- **One owl source:** body, eyes, beak and the closed eyes come from `jander.ui.drawing`
  (`OWL_BODY`, `EYES`/`EYE_R`, `BEAK`, `CLOSED_EYES`); `tests/test_owl_shapes.py` fails if any
  asset or board drifts. Kept differences, on purpose: the full face (face line, wings) only at
  48 px and up. The sleeping (Offline) owl is the same filled owl with its eyes cut as closed
  lines (changed 2026-12-08 from an outline). The closed eyes are derived from the eye radius, so
  they follow any change to the eyes.

**Linux (GNOME Wayland):** native Wayland clients can't stay on top or pick their position, so
the panel window runs under XWayland (`QT_QPA_PLATFORM=xcb`) as an override-redirect window
(`Qt.X11BypassWindowManagerHint`); otherwise mutter pushes it into the work area, off the dock
and the top bar. Spike results on odin (GNOME 50, two 1920x1080 screens at 180/144 Hz), with the
pointer driven through the portal (`spikes/edge_panel.py`): the edge opened the panel on every
touch on all five outer edges tried, fully open in about 230-270 ms after touching the edge
(including the 200 ms slide), and the slide paints a new frame every 4 ms (median; worst 19 ms).
Trade-off at the top and bottom: the 3 px strip sits over the top bar or dock along the panel's
length. Override-redirect windows don't take keyboard focus, so the panel holds no text fields;
anything that needs typing opens the main window.

**Windows:** the same Qt code (`spikes/edge_panel_window.py`) with a topmost tool window that
doesn't activate (`WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST`). Fully transparent
pixels of a layered window let clicks through, so the hover strip uses alpha 1/255. Snap targets
use the monitor rectangles; the taskbar edge is allowed (the panel sits over it, as on GNOME).
Testing: a GitHub Actions `windows-latest` job launches the panel, moves the pointer to the edge
with SendInput, screenshots the hidden and open states (uploaded as artifacts) and asserts the
panel's pixels appear and disappear; plus a short manual checklist in a Windows VM before each
release (two monitors with different scaling, taskbar on each side, reduced animations on).

## Theme and type

`design/tokens.json` is the single source of colours, type, spacing and motion, for the code
and for the fidelity score; `design/build_theme.py` generates and checks it. One palette for
everyone, from the logo green (#468C4E, logo only) on pearl and slate. No pure white or black
anywhere: light themes sit on pearl (#F7F5F0 surface, #EEECE5 page), dark themes on dark slate
(#1E242C surface, #161B22 page), text is slate ink (#1E252D) or pearl (#ECE9E1), and even the
high-contrast themes use #FAF9F5 and #10151B. Status text has its own `*-text` tokens that
pass AA on the surface and on their soft tint. Four variants: light, dark, high-contrast light and high-contrast dark. Every text pair passes WCAG
AA. Status colours (success, warning, error, info, recording) are icon and badge fills that
step in lightness, checked under simulated protanopia, deuteranopia, tritanopia and
achromatopsia, and state is never shown by colour alone: each status has its own icon and
word. Type: Inter (text optical size, +0.01em tracking at UI sizes and never negative, no
ligatures, tabular numbers) and JetBrains Mono for scripts and logs, both bundled.

## Offline (air-gapped) use

jander works with no network at all. No telemetry and no update checks unless the user opts
in. An "Offline mode" setting blocks every network call (and turns off the API fallback). Fonts
and everything else ship in the installer; vision models can be imported from a file or folder
(USB drive) with a SHA-256 check. CI runs the test suite with networking disabled so this stays
true.

## Vision-model fallback (optional)

When a template and OCR both fail, jander can ask a small local vision model "where is the
Save button?" on the current screenshot. Default: Holo2-4B; optional downloads: Qwen3-VL-2B
(light, CPU or small GPU) and GroundGUI-8B (most accurate, 8 GB+ GPU). All are freely
redistributable. They run through llama.cpp's `llama-server` (GGUF; CUDA, Vulkan or CPU) over
local HTTP, with Ollama as an alternative; bringing your own Anthropic API key is a further
option when not offline. Models are optional downloads or offline imports, never bundled. When
the model rescues a step, jander asks the user to confirm and offers to save a new template, so
later runs stay deterministic. Skipped for licensing: OmniParser (AGPL) and Moondream (custom).
Before fixing the default, benchmark Holo2-4B and Qwen3-VL-2B on odin.

## Agent access (MCP server)

`jander mcp` serves the Model Context Protocol on stdio (no network, no MCP library) so agents
such as Claude can use jander. Add it to an agent, for example Claude Code:
`claude mcp add jander -- jander mcp`. It is a thin front door: each tool call becomes a job on
the jander service, so it reuses the one portal session (the user's own GNOME consent and restore
token), waits its turn behind other screen jobs, and pauses while the person uses the computer.
It works the same on Windows.

Tools: `jander_screenshot` (PNG, or JPEG on request; longest side 1568 px, with the mapping back to
desktop coordinates), `jander_find` (image template or OCR text, desktop coordinates and scores,
best score when missing), `jander_click` (point, image or text), `jander_type`, `jander_press`,
`jander_drag`, `jander_scroll`, `jander_save_template` (teach once: save a crop for scripts),
`jander_list_scripts`, `jander_run_script`, plus `status`, `jobs`, `job`, `cancel`, `stop_all`,
`schedules`. Read-only and acting tools carry MCP annotations. All coordinates are desktop logical
pixels, as in scripts.

Guards:

- **Off by default:** nothing listens; it runs only when the person adds it to an agent's config.
- **Consent per agent on first use:** the agent's name comes from the MCP handshake. Agent apps
  that support MCP elicitation ask the person there ("Let Claude Code see your screen and use your
  mouse and keyboard through jander?"), so the model can't answer for them; otherwise the tool
  replies with `jander agents allow "NAME"` for the person to run. `jander agents` lists, allows
  and forgets. Answers live in `agents.json` in jander's config folder. Status and job tools need
  no consent.
- **Stop shortcut wins:** Ctrl+Alt+End cancels the running agent job (typing stops within 16
  characters) and holds all agent input until the person runs `jander agents resume`. There is no
  tool to resume.
- **Indicator:** the service reports `agents.driving` and `agents.last` in `status`; the edge tab
  and tray will show it (mockup first).
- Respects offline mode (it never uses the network).

Measured on the fake backend (2026-12-08, cloud CPU): press 0.4 ms, click 53 ms (50 ms of it is the
Bot's click delay), screenshot 46 ms PNG / 14 ms JPEG per call, end to end through the service.

Other Linux MCP servers exist (for example wayland-mcp and computer-use-linux, which also use the
portal or AT-SPI); jander's angle is image and text targets that replay deterministically, saved
scripts, and the same tool on Linux and Windows.

## Release and antivirus

Confirmed 2026-12-07. Full review: https://claude.ai/artifact/6M9NRudvjpvvhuoXrBKbPq

Windows: a signed MSIX downloaded from GitHub Releases is the main channel (signed MSI if MSIX
causes trouble), the same file for connected and air-gapped machines, plus a winget manifest
pointing at it. No Microsoft Store. Ubuntu: Flathub, plus a .deb on GitHub Releases for offline
installs. Developers: `pipx install jander` from PyPI.

Build: a folder layout inside the package (official embeddable CPython plus a small signed
launcher, or Nuitka standalone; a spike scans both). Never a one-file self-extracting build, no
UPX, no obfuscation. Consistent publisher, product name and version metadata in every binary.

Signing: SignPath Foundation (free for open source) signs every binary built from our source,
SHA-256 digests, RFC 3161 timestamps, one identity for life. SignPath cannot sign third-party
files, which leaves about 22 unsigned numpy and OpenCV DLLs (PySide6's are all signed by The Qt
Company). Drop OpenCV's unused FFmpeg DLL, then test the package on a Windows 11 VM with Smart App
Control on. Only if that blocks: Certum Open Source certificate (EUR 49 a year, signed on the
person's computer with a phone code) for the remaining third-party DLLs. No EV, no Azure.

Release gate: Defender scan (`MpCmdRun`, fresh signatures) of the signed package on
`windows-latest`, ClamAV on Ubuntu, signature check of every PE file; any hit blocks the release.
Publish SHA-256 hashes, an SBOM and a build attestation. VirusTotal upload is a manual maintainer
step, never done by jander. Any false positive is reported the same day to Microsoft and the
vendor. A docs page lets enterprises allow jander by publisher. Behaviour stays transparent
(visible tab and tray, explicit consent, no hidden input capture). The first weeks of a new
release may show a SmartScreen prompt until reputation builds; the download page says so.

## Releases and CI/CD

Added 2026-12-07, approved by the person. Kept small for a solo project where most commits go
straight to `main`.

**Versions and tags.** SemVer, `0.x` until the first stable release. A release is an annotated
tag on `main`: `v0.3.0` for stable, `v0.3.0b1` for a beta (PEP 440 form, so the tag, the Python
package and the installers all show the same version). The version comes from the tag through
`hatch-vcs`, so there are no version-bump commits. Two channels only: stable and beta.

**Changelog.** `CHANGELOG.md` keeps an "Unreleased" section that each change adds a line to, the
same way PLAN.md is ticked. The release job turns that section into the release notes. Commit
messages stay in the repo's current "Area: what changed" style; release-please and Conventional
Commits were considered and left out because they would need a new commit style and a bot PR for
little gain on a solo project.

**Hooks (local, fast, optional).** The repo had no git hooks and no pre-commit config on
2026-12-07. Add one `.pre-commit-config.yaml`, every hook pinned to a commit SHA: ruff (lint and
format), check-yaml and check-toml, end-of-file and trailing whitespace, a large-file guard
(500 KB, `assets/` and `design/` excepted), and gitleaks for secrets. CI runs the same config
with `pre-commit run --all-files`, so the hooks only make failures show up sooner and CI stays
the real gate. No pre-push test hook: the suite runs in CI on both OSes.

**On every push and pull request** (`ci.yml`, extends today's matrix):

| Job | Runs on | What |
| --- | --- | --- |
| lint | Ubuntu | pre-commit (ruff, gitleaks, file checks) |
| test | Ubuntu and Windows, Python 3.12 and 3.13 | pytest; Windows live edge-panel test (as today) |
| offline | Ubuntu and Windows | pytest with networking blocked |
| audit | Ubuntu | pip-audit on dependencies |
| decks | Ubuntu | render generated .pptx with LibreOffice, compare snapshots (once the deck builder lands) |
| package | Windows, nightly and on changes to packaging files | unsigned folder build plus a Defender scan, so false flags show up weeks before a release |

**On a tag** (`release.yml`):

Built so far (2026-12-12): the tag must be on `main` and have notes in CHANGELOG.md (the section
named after the version, else Unreleased; `tools/release/notes.py`). Then the CI tests, wheel and
sdist (the wheel is installed in a clean venv outside the repo and must report the tag's version
and find its assets), Defender and ClamAV scans, an SBOM of the wheel with its dependencies
(CycloneDX), SHA256SUMS, build provenance, and a draft release. Actions are pinned to commit SHAs.
The wheel carries `assets/` and `design/tokens.json` under `jander/_data/` (`jander.resources`
finds them there, or in the repo). Steps 1-3 for installers and signing, and PyPI, are still to do.
The full target:

1. Build the wheel and sdist, the Windows folder and MSIX, the .deb, and the Flatpak bundle.
2. Send Windows binaries to SignPath. Its per-release manual approval is the person's sign-off.
3. Scan the signed files: Defender on `windows-latest`, ClamAV on Ubuntu, `signtool verify` on every PE.
4. Create a draft GitHub Release with the files, SHA-256 checksums, an SBOM, build provenance
   (`actions/attest-build-provenance`), and the notes from CHANGELOG.md. Betas are marked
   pre-release.
5. Manual check on a Windows 11 VM with Smart App Control on, then the person presses Publish.
6. On publish: upload to PyPI with trusted publishing (no stored token). For stable releases
   only, open the winget-pkgs update and the Flathub manifest update. Betas go to GitHub and PyPI
   only.

Publishing jobs run in a GitHub `release` environment that needs the person's approval. The only
stored secrets are the SignPath API token and a token for the winget-pkgs pull request. Each
release also attaches an offline bundle (the MSIX, the .deb, and a wheelhouse zip for `pipx`)
for air-gapped machines.

## Speed (measured on odin, 2026-12-07)

| Step | Median |
| --- | --- |
| Grab one 1920x1080 screen | 0.7-0.9 ms |
| Grab both screens (3840x1080) | 2.6 ms |
| Find a 64 px target, one screen / both screens | 8.3 ms / 17.6 ms |
| Find it in a 400x300 region | 2.1 ms |
| Capture -> find (region) -> pointer move sent | 3.8 ms |
| Portal session open with the saved grant (no dialog) | 256-298 ms |

Rule: measure, don't assume. `jander bench` reproduces these.

## Mockups at real size

Every board is drawn at 1 CSS px = 1 logical px of the app at 100% display scaling, so a
20 x 58 tab on a board is 20 x 58 on screen (twice that in device pixels at 200%). Zoomed views
say so ("zoomed 3x") and sit next to a real-size copy. Desktop scenes (EdgePanel) are a
1280 x 800 desktop, smaller than most real screens, so the panel and tab look bigger next to it
than they will on a 1920 x 1080 or larger screen. To judge size, view a board at 100% canvas zoom.
The app is built from the same numbers, and the fidelity score compares them.

## UI fidelity score

The UI is built to match the mockups. Each mockup region carries a `data-ui` name; the built
Qt widgets carry the same names (`objectName`). A test renders each screen of the app and the
matching mockup board at the same size and theme, crops each named region and compares them
(structural similarity plus layout boxes: position and size within 4 px). The score per screen
is the share of regions that pass; it must be 100% for a screen to count as done, or the gap is
written down and approved.

Every screen is scored in all four themes (light, dark, light high contrast, dark high contrast).
A board with no frame for a theme, or no `data-ui` regions, leaves nothing to score against, so
the screen **fails** for that theme (rule from the person, 2026-12-08). Boards mark each frame
with `data-theme="light|dark|light-hc|dark-hc"`; `jander.ui.fidelity.gaps()` lists what a board
still lacks, before any pixels are compared.

**Built (2026-12-11): `tools/fidelity/score.py`.** For each window frame on a board (GNOME and
Windows) and each theme, Chromium draws the board (bundled fonts) and the app is built offscreen in
the same state and frame at the board's size. Regions are matched by name and nearest position.
Match = structure 40 % (board regions present; app regions the frame doesn't show count against) +
layout 35 % (position and size per axis, against a tolerance that scales with the region: full marks
within 10 % of its size, 1-4 px, none at 50 %, 6-24 px) + style 25 % (the worst of the region's
background, border and, on one-line regions, text colour, OKLab; live pictures skipped). Since
2026-12-18 broken parts are defects, not just a lower average: every board region missing from the
app and every region with zero layout or zero style marks costs 5 points, like a quality defect, so
page score = min(match, 100 - 5 x defects). Windows frames leave out the title bar (Windows draws
it). A page's score is its lowest frame. `tests/test_fidelity_score.py` fails below 90 on the
unrounded score (89.6 fails; skipped without node + Playwright). `tests/test_fidelity_math.py` checks
the maths on synthetic pictures (docs/FIDELITY.md). Scored:
every window page (GNOME and Windows frames), the Windows Sandbox states, the edge panel and the
Protected apps window (on, off and the confirm question; 98 to 100 on 2026-12-12), in all four themes.

**Pixel score (2026-12-11, gate 90 since 2026-12-12): `tools/fidelity/pixels.py`.** For parts with
no regions to measure: the edge tab in every state, the drag strip and hint, the private-desktop setup
cards, the New desktop dialog and the panel's Desktops row. Each copy on its board is screenshotted
(snapped to whole pixels, reduced motion) together with what's behind it; the app's part is drawn
offscreen on a 1920 x 1080 screen and laid over that backdrop where it's see-through. Score = size
35 % (the content's bounding box, per axis with the same size-scaled tolerance) + pixels 65 % (every
non-background pixel, 1 px blur, OKLab, each pixel against the closest of its 3 x 3 neighbours in the
other picture: full within dE 3, none at dE 15). Each row of content, and each word or icon in it, is
lined up on its own within 3 px. `tests/test_fidelity_pixels.py` fails below 90 in any of the four
themes. The tray menu is drawn by the system, so it is checked by its rows and words (must be 100).
The failed-start page is compared with its reason column at the board's 278 px (the window can't be
as narrow as the board's card). Text matches the boards only with their exact type settings: Inter
at 0.16 px tracking (the boards' 0.01em of a 16 px root, inherited), tabular figures where a board
marks numbers (.num), no QLabel indent.

**No extras.** Nothing goes into the app that no board shows: no widget, tooltip, menu entry,
popup, notification, state or interaction (hover, focus) without a mockup first. Every element
the app can show carries its board's `data-ui` name (`objectName` in Qt, or a name in
`jander.ui.app.inventory()` for states and interactions), and `tests/test_no_extras.py` fails on
any name that no board has. It runs in CI on Ubuntu and Windows, and before any UI is reported as
done. (Added 2026-12-08 after a tab tooltip and a tray menu went in without mockups.)

## Size of the download

Kept small without hurting speed: `opencv-python-headless` (no GUI parts), PySide6 with only
the Qt modules used, fonts subset to the needed scripts, a one-folder build (no self-extracting
one-file bundle), and vision models as optional downloads or offline imports, never in the
installer.

## Testing

- Unit tests use synthetic screenshots drawn with OpenCV, and saved screenshots under
  `tests/data/`. The `FakeBackend` serves frames and records every input call, so actions,
  replay and the recorder's cropping are tested without a display.
- GitHub Actions runs the suite on `ubuntu-latest` and `windows-latest`; the Windows job also
  runs a live smoke test of the Windows backend.
- `jander doctor` checks the live setup on a real desktop (portal versions, PipeWire, uinput
  access, Tesseract) and `jander doctor --live` opens a portal session and does a round trip.

## Roadmap

| Step | What |
| --- | --- |
| 0.1 | Scaffold, design, vision, Bot, fake backend, YAML replay, CLI, CI |
| 0.2 | Portal backend live-tested on odin; uinput fallback; recorder |
| 0.3 | Windows backend in CI; OCR actions; debug screenshots |
| 0.4 | Edge panel and main window in PySide6 from the mockups; hotkeys (GlobalShortcuts portal) |
| 0.5 | Point-and-label editor; MCP server |
| 0.6 | Local vision-model fallback; offline model import; signed Windows installer |
| later | Playwright add-on |

## Protected apps (games) (decided 2026-12-09)
jander takes no screenshots and sends no clicks, keys or moves while a protected app runs
(`src/jander/protected.py`, enforced in `Bot` before every grab and input, and before recording).
The list is `protected.txt` in jander's config folder: the person's games (Wakfu, Dofus), any
Steam game (`steamapps/common` in a process's path, Proton included), and anti-cheat services
(EasyAntiCheat, BattlEye, Vanguard, FACEIT, ACE, nProtect, XIGNCODE); users add more. Detection
only reads the running process list, like a task manager: no opening, reading or injecting into
other processes, no drivers, so there is nothing for anti-cheat to flag. On by default in every
build and in CI. People can turn it off themselves with `jander protected off` (decided 2026-12-12): it
prints a caution (games ban automation) and asks before turning off, the choice is saved in `protection.txt`
in the config folder, so it is remembered across restarts and logins (read by the service within 2 s), `jander protected on` turns it back on, and
`jander doctor` warns while it is off. The same switch is on screen in the Protected apps window
(`jander protected window`, board "Protected apps switch", approved 2026-12-12): on by default with the
caution, a question before it turns off (Keep it on is the default button), and a warning while off. Separately, a developer override is a line `JANDER_DEV_ALLOW_PROTECTED=1` in `.env.local` at the root of a
git checkout (gitignored). It is read only when jander runs from that checkout, so installed and
packaged builds can never be overridden, and an environment variable alone does nothing
(`tests/test_protected.py` also fails if `.env.local` is ever tracked). A job that hits the guard fails with a plain
message; an on-screen "paused for a game" state needs a mockup first.
