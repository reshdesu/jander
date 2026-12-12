# jander plan

The plan to follow and resume from. Tick boxes as work lands, and keep **Now** current.
How things work: [SPEC.md](SPEC.md). Why: [DECISIONS.md](DECISIONS.md).
Mockups: https://claude.ai/artifact/MzFtkoMdNhFKJSuPwUesLA

## Now

- **Live checks ready to run (2026-12-12):** `.venv/bin/python tools/live/odin_checks.py` walks the
  person through recorder replay (10 clicks, grid moved), the stop shortcut (press to cancel, goal
  100 ms) and the GNOME dialog names; results go to `tools/live/results.md`. Needs the person at odin.

- **Overnight 2026-12-12 (PR 13, on top of 12 and 11):** delete a script (trash icon + Delete key,
  asks first, moves to the Trash with its crops); toolbars are joined icon groups with tooltips
  (boards approved); play/hand icons optically centred; fidelity score now capped by design
  quality (tools/fidelity/quality.py: clip, centring, heights, contrast; docs/FIDELITY.md), which
  caught the protected window drawing no background in dark and a cut-off Windows tile line.
  Release: 0.1.0b2 decided (keeps the giskard v0.1.0b1 draft), changelog folded, local build and
  twine check pass; docs/RELEASE-CHECKLIST.md lists the steps that need the person's yes.
  Waiting on the person: "Follow the system theme" board; stronger high-contrast group outline;
  pixel score of drag hint and setup cards (board text renders ~4.5% wider than Qt, cause open).

- **Protected apps switch (2026-12-12):** `jander protected off|on|status` with a caution, on by
  default, doctor warns while off. On-screen switch built to the approved board (`jander protected window`).
  Next: decide where the window opens from (tray menu or panel), which needs a mockup first.

- **Renamed giskard to jander (2026-12-12):** giskard is taken on PyPI. Package, module, command,
  app id `io.github.reshdesu.jander`, `JANDER_*` env vars, MCP tools, config dirs, assets, docs,
  mockups (repo and canvas) and CI renamed; GitHub repo is now reshdesu/jander (PR 11). Next: the
  person approves the screen-share prompt again (new app id), then a new beta tag replaces the
  giskard-named v0.1.0b1 draft.

- **Security review before the first beta (2026-12-12):** gitleaks over all history clean; Sandbox
  helper now token-guarded; CI pinned and read-only; SECURITY.md added. Open for the person: commit
  author email on GitHub web merges, and whether to re-tag v0.1.0b1 with the fix.
- **Release pipeline (2026-12-12):** version from the git tag (hatch-vcs), `CHANGELOG.md`,
  `release.yml` on `v*` tags: CI tests, wheel + sdist (checked outside the repo), Defender and
  ClamAV scans, SBOM, SHA256SUMS, build provenance, DRAFT release (betas marked pre-release). The
  person presses Publish. First beta v0.1.0b1 is the Python package only. Next for releases:
  installers (packaging spike), SignPath, and a PyPI name ("jander" is taken on PyPI).
- **Last done (2026-12-07):** architecture approved; three spikes done (see SPEC "Spike results");
  first slice of the jander service: local socket, job queue with a screen lock per desktop,
  CLI client (`jander service`, `submit`, `jobs`, `service-stop`); screen jobs pause while the
  person uses the computer (own input is ignored); scheduler reads one YAML file per schedule;
  Windows recorder with hooks (CI green); EdgeTab mockup board.
- **Waiting on the person:** mockup sign-off (Theme, Type, re-themed screens; EdgePanel and EdgeTab signed off 2026-12-07);
  the one screen-sharing prompt (see 2026-12-08 below).
- **Edge tab (2026-12-07, latest):** chevron in a fixed lower slot; upper slot shows the owl, or a
  status symbol (REC dot in viewfinder corners, green tick, amber "!"); sweep in the state colour for
  Running/Recording/Needs a look; outline uses border-strong; Done tick stays until hover or open.
  Owl turns green while running; one 1 px outline for all states. Signed off 2026-12-07.
  To check once built: REC corners on a real screen at 100%/200%.
- **Owl states:** one icon family for every state display (SPEC "Owl states"); placement decided
  2026-12-08: corner badge below 48 px, speech bubble at 48 px and up (OwlStates board). Tray icons
  exported to `assets/tray/` (8 states x 16/24 px x dark/light panel) by `design/mockups/export_tray.py`.
- **2026-12-08:** person approved the four open items. Done: libpipewire-0.3-dev installed; jander
  starts at login (systemd user unit, running); jander registers its app id with the portal.
  Waiting: the one screen-sharing prompt under the name "jander". It needs odin unlocked (GNOME
  refuses while locked; jander now says so). Retry with a one-step `play` job via `jander submit`.
- **Live checks on odin, 2026-12-08 evening:** sharing prompt named jander, allowed; GNOME
  shortcut dialog approved, `jander hotkeys` shows Ctrl+Alt+End ready (press-to-stop on Linux not
  timed yet). `jander record` watched the real pointer with no grab: 29 clicks, crops at the right
  spots (editor tabs readable). Blank-editor clicks give featureless crops (known). Replay not run
  yet: it would also replay typed text, so do it with the person watching.
- **Release plan (2026-12-07, confirmed):** signed MSIX on GitHub Releases + winget, Flathub + .deb,
  SignPath signing (Certum only if a Smart App Control VM test blocks), tag-driven releases and
  pre-commit hooks; see SPEC "Release and antivirus" and "Releases and CI/CD", Phase 5.
- **2026-12-08 late:** `jander ui` (tray owl + edge tab, follows the service; recorder reports
  Recording), checked on odin. Edge tab option B. One owl source + shape test. Mockups tidied into
  rows with a Rejected row. Every window board has all four themes (Theme tweak, `data-theme`).
  No-extras check (`tests/test_no_extras.py`) removed an unmocked tab tooltip and tray menu, and
  found 3 tab states with no mockup: Paused, Needs your OK, Offline, now on the EdgeTab board for review.
- **Wound down 2026-12-09 (usage limit).** Live on odin and verified: new panel, recording in the
  panel (live steps, Pause/Resume, Undo, Stop and save; clicks on jander itself ignored), Record
  start retries silent GNOME streams and shows why if it still fails, 20 x 58 tab joined to the
  open panel as one shape, REC viewfinder icon. jander service + UI left running on odin.
  Next: the person tries Record themselves; fidelity check for the new Record icon and the failed
  start line; Windows CI run of the recorder link on the VM.
- **Panel rebuilt 2026-12-09 to the PanelModern board** (first run, ready, running; content height,
  12 px corners, Stop everything keys at the bottom), and the recording state (the panel is the
  Recorder: captured steps with crops, Pause/Resume, Stop and save, Undo last step, via
  record_link and the service). Next: live check on odin when the person isn't gaming (record a
  short flow from the panel, undo, save, replay), then the Recorder pieces on Windows CI.
- **Built 2026-12-09:** edge tab shows the selected owl icon in every state (assets/tab/, from
  `export_tray.py`); tray menu with Open panel / Stop everything / Quit jander; Inter and JetBrains
  Mono bundled. Next: Recorder window from the Recorder board, then the replay test on odin.
- **Edge panel built 2026-12-08** (`src/jander/ui/panel.py`): slide in/out, run status + Stop, Record,
  New script, scripts with Run. Left to do: drag the tab to any outer edge (top/bottom need the wide
  layout), remember the spot; bundle Inter + JetBrains Mono (asked the person to OK the download).
  Until the main window exists the open-window button opens the scripts folder.
- **Next step (order approved 2026-12-08):** 1) high contrast: done, waiting on review; 2) edge panel
  (drag/snap left) and Recorder window from the boards; 3) replay test on odin with the person watching; 4) "agent is
  driving" mockup, then a live MCP test. Then the signed Windows installer, then screenshot-to-PowerPoint.
- **Private desktops (2026-12-10, PR 8):** Linux backend (headless mutter), service manager, jander
  window with the Desktops page, focus view with Take over, panel Desktops row; headless CI job runs a
  real desktop; end-to-end checked headless (service + mutter + window). Waiting: the person's pick for
  Windows (Sandbox is one instance at a time), and a slot for the live check on odin. Scripts page,
  one-script view and Failure page (See why, fixes, Ctrl+Z, run again from the step) built to the
  boards approved 2026-12-10 (SPEC "Scripts and Failure pages").
- **Mockup sources:** `design/mockups/` holds the generators and board files. Rebuild with
  `python3 design/build_theme.py`, then the `gen_*.py` scripts, and publish the boards to the
  mockups artifact as files under `project/`.

## How to resume

1. Read this file's **Now**, then the first unticked box in the current phase.
2. `uv venv --python /usr/bin/python3 --system-site-packages .venv && uv pip install --python .venv -e ".[dev]"`
3. `.venv/bin/pytest` must pass before and after a change.
4. Live checks on odin: `.venv/bin/jander bench` and `.venv/bin/python spikes/edge_panel.py`.
   GNOME asks once to share: click each screen (no "all screens" button), "Allow remote interaction" on, "Remember" ticked.
   `jander forget` drops the saved grant.
5. Any UI change: update the mockups first and get the person's review.
6. Commit small, push to main, keep CI green (Ubuntu and Windows), update **Now**.

## Phase 0: foundation (done)

- [x] Repo, licence, README with repo and mockups links
- [x] Stack decided: Python + PySide6, OpenCV 5
- [x] Core: geometry, frames, vision (coarse-to-fine), Bot actions, YAML scripts, CLI
- [x] FakeBackend tests (24), CI on Ubuntu and Windows, Python 3.12 and 3.13
- [x] Linux portal backend: RemoteDesktop + ScreenCast, restore token, PipeWire via GStreamer
- [x] Windows backend: mss + SendInput, live-tested in CI
- [x] Final logo (filled owl) in `assets/`

## Phase 1: prove it on odin (done)

- [x] Live bench: 3.8 ms capture -> find -> move; 256 ms reconnect with the saved grant
- [x] Both screens shared (one PipeWire connection per stream)
- [x] View-only grant detected and explained
- [x] Always-on-top: works under XWayland, not native Wayland
- [x] Edge panel spike: invisible strip + tab, opens on every touch on all five outer edges,
      drag to any edge or monitor, snap, remember, 4 ms frames on a 180 Hz screen
- [x] Theme tokens with WCAG and colour-blind checks (`design/tokens.json`)
- [x] Theme, Type and EdgePanel mockup boards; Inter everywhere
- [x] Pearl and slate neutrals (no pure white or black); every board moved onto the tokens

## Phase 1.5: architecture rethink

- [x] Architecture diagram covering every use case in SPEC, both OSes, offline:
      https://claude.ai/artifact/FQ4yLY17Sw1J3W2DcTedy3 (source `docs/architecture/index.html`)
- [x] Person approved it (2026-12-07); recorded in DECISIONS with the antivirus changes
- [x] SPEC has the target architecture
- [x] Spike: idle and input detection (own input counts as activity on both; see SPEC)
- [x] Spike: a background process reuses the grant (grant is per app id)
- [x] Spike: hidden desktop on Linux works via Mutter's API; needs its own home folder
- [x] Re-order the phases below around the service

## Phase 2: the jander service (both OSes)

- [x] `jander service`: JSON-RPC over a current-user-only socket (Unix 0600 / named pipe ACL)
- [x] Job queue with a screen lock (one screen job per desktop) and parallel background jobs
- [ ] Front doors as thin clients: CLI done (`jander service | submit | jobs | service-stop`); MCP and UI later
- [x] Own-input bookkeeping and "user is back" pause (idle clock minus own input; pauses between steps)
- [ ] Real pointer check from ScreenCast cursor metadata (with the recorder); pausing inside a long wait step done 2026-12-12 (PR 15)
- [x] Scheduler: one YAML file per schedule (`at` + `days`, or `every`), `jander schedules`
- [x] Login start (Linux): `jander autostart on|off|status`, systemd user unit `app-io.github.reshdesu.jander.service`;
      on on odin since 2026-12-08. Windows MSIX StartupTask comes with packaging. First-run ask comes with the UI
- [x] Linux hidden desktop as a job target, with its own home and config folders (private desktops, 2026-12-10)

## Phase 2b: core gaps (both OSes)

- [x] Windows CI: edge panel opens and hides (green on windows-latest, 3.12 and 3.13)
- [x] Windows recorder: low-level hooks only while recording, pass-through, frame from before
      the click; CI plays the user on a test window and replay finds every crop
- [ ] Linux recorder without grabbing: evdev events + ScreenCast cursor metadata. pipewiresrc
      doesn't pass cursor metadata on, so this needs a small native PipeWire reader, which needs
      `libpipewire-0.3-dev` (asked 2026-12-07). Accept: record 10 clicks, replay finds all 10.
      Built 2026-12-08: `src/jander/native/pw_cursor.c` (built on first use, CI builds it),
      portal asks for cursor metadata, `jander record` watches the real pointer and grabs nothing
      (falls back to grabbing if the helper can't run). Live on odin 2026-12-08: 29 clicks recorded
      without grabbing; replay check still to do: `tools/live/odin_checks.py replay` (2026-12-12)
- [ ] Stop shortcut: GlobalShortcuts portal / RegisterHotKey. Accept: stops a run within 100 ms.
      Built 2026-12-08 (default Ctrl+Alt+End, `jander service --stop-key`); Windows CI green (hotkey fires and cancels a running job in under 100 ms);
      Linux portal path needs a live check (GNOME shows its shortcut dialog once): `tools/live/odin_checks.py stop`
      times key press (GNOME's timestamp) to job cancelled
- [x] OCR default chosen (Tesseract vs RapidOCR) after a quick accuracy and speed check: Tesseract
      (2026-12-12; 99.7% vs 99.4% word recall, 201 vs 676 ms; see DECISIONS). Installed on odin
- [ ] Missed-screen check: compare shared streams with the OS's monitors and name any screen
      jander can't see, with a button to ask again. Accept: share one of two screens, get told.
      Detection done 2026-12-12 (PR 16: `jander/screens.py`, service status, doctor); the
      on-screen notice and "ask again" button need a board first
- [ ] GNOME's share dialog says "An app": install a `.desktop` file and register the app id
      (host Registry portal) so it says jander. Accept: dialog names jander. Built 2026-12-08
      (`autostart on` installs the .desktop file; PortalBackend registers the id); check the dialog
- [x] Typing beyond US layout (keysym path on Linux, Unicode SendInput on Windows)
- [ ] Colour and gauge watches (SPEC "Watching an area"; asked 2026-12-12). Steps 1-5 done
      2026-12-12 (PR 21): `vision.colour_share` / `gauge_level` (HSV, 4 directions, text over the
      bar, scaling), Bot `color_share` / `wait_color` / `gauge` / `wait_gauge` with anchored boxes,
      YAML `wait_color` / `wait_gauge` (`optional: true` is the "if"), MCP `jander_area`, speed
      0.05-0.09 ms per box, Windows CI test window (light turns red, bar drains).
      Left: 6. UI, board first: pick a box and colour in the Target editor (Labeler board), and a
         "Watch this area" step in the recorder. Not built before the person approves the board.
      Later, with Visual testing: the same checks as assertions (`expect_color`, `expect_gauge`).

## Phase 3: UI from the mockups (after sign-off)

- [ ] Mockup sign-off from the person
- [x] Qt theme from `design/tokens.json` (light, dark, both high-contrast), follows the OS
      setting live (2026-12-12, SystemTheme board); Inter and JetBrains Mono bundled and subset
- [ ] Edge panel (EdgePanel board): tab, panel, activity indicator, drag/snap/remember,
      reduced motion. Linux XWayland override-redirect; Windows tool window
- [ ] First run, Scripts, Recorder, Failure, Target editor windows
- [x] Fidelity score test per screen and theme (2026-12-11): regions for window pages and panel (gate 90, all four themes 95-100); pixel score for edge tab, drag strip and hint, setup cards, dialog, Desktops row (94-100, gate 90 in all four themes; 2026-12-12); tray menu rows and words 100. All parts 94-100
- [ ] Windows: screenshots of each screen in CI, VM checklist run once

## Phase 4: agents and smarts

- [ ] Demand and market review, including current agent workflows (see SPEC, To research)
- [ ] Screenshots to PowerPoint: user-defined multi-shot layouts, template placeholders, reorder,
      python-pptx export; LibreOffice render + snapshot test in CI
- [ ] Background daemon, job queue and scheduler; idle/away runs that pause on input; hidden
      desktop on Linux (nested headless session) and Windows (separate session or VM)
- [x] Custom hotkeys (2026-12-08): YAML file per hotkey, registered by the service with the stop key;
      `jander hotkeys`; Windows CI presses one and sees the job start. GNOME dialog: live check
- [ ] Quick lookup templates (search, chat site)
- [ ] App packs: label elements, name actions, loop over data lists, share packs
- [ ] Visual testing mode: assertions, failure shots, CI exit codes, MCP-driven runs

- [x] MCP server first slice: `jander mcp` (stdio, no library, off unless an agent config runs
      it); tools status, run_script, jobs, job, cancel, stop_all, schedules, all through the service
- [x] MCP: screenshot, find (image/text), click, type, press, drag, scroll, save_template,
      list_scripts; per-agent consent on first use (elicitation, or `jander agents allow`); the stop
      shortcut holds agent input until `jander agents resume`; Windows CI drives it live
- [ ] MCP: on-screen indicator while an agent drives (service reports `status.agents.driving`;
      the edge tab and tray look need a mockup first); live check on odin with Claude Code
- [ ] Local vision fallback: benchmark Holo2-4B vs Qwen3-VL-2B on odin, pick the default,
      llama.cpp server integration, confirm-and-save-template flow, optional bigger models
- [ ] Offline mode setting; offline model import with SHA-256 check; CI run with no network

## Phase 5: release

- [ ] Hooks: `.pre-commit-config.yaml` (ruff, file checks, 500 KB guard, gitleaks; SHA-pinned) + CI lint job
- [ ] CI: offline job, pip-audit, nightly unsigned package build + Defender scan
- [x] Versions from tags (`hatch-vcs`), `CHANGELOG.md` with an Unreleased section (2026-12-12)
- [ ] `release.yml` on `v*` tags (first slice 2026-12-12: tests, wheel + sdist, Defender + ClamAV, SBOM,
      checksums, provenance, draft release; still to add: installers, SignPath, PyPI): build, SignPath, rescan, draft release with checksums/SBOM/provenance,
      `release` environment approval, PyPI trusted publishing, winget + Flathub updates for stable only
- [ ] Packaging spike: embeddable CPython + signed launcher vs Nuitka standalone (folder), scanned side by side
- [ ] Windows: MSIX on GitHub Releases + winget manifest (no Store); Linux: Flathub + .deb; PyPI for pipx
- [ ] Apply to SignPath Foundation after the first public release; "Code signing policy" page; sign every own PE
- [ ] Drop OpenCV's FFmpeg DLL; test the signed package on a Windows 11 VM with Smart App Control on;
      Certum Open Source cert (EUR 49/yr) only if third-party DLLs are blocked
- [ ] CI release gate: Defender (MpCmdRun) on windows-latest, ClamAV on Ubuntu, signtool verify of every PE;
      SHA-256 hashes, SBOM, build attestation; manual VirusTotal check; false-positive report routine
- [ ] Enterprise allowlisting docs page (publisher, thumbprint, hashes, WDAC/AppLocker rules, behaviours)
- [ ] Offline installer; no telemetry or update checks unless opted in
- [ ] Docs: user guide, script format, MCP setup

## Reference: measured on odin (2026-12-07)

| Step | Median |
| --- | --- |
| Capture -> find (400x300 region) -> pointer move | 3.8 ms |
| Find 64 px target, both screens | 17.6 ms |
| Reconnect with saved grant | 256 ms |
| Edge touched -> panel fully open (200 ms slide) | 230-270 ms |
| Slide frame interval | 4.1 ms median, 19 ms worst |
