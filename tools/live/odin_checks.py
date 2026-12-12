"""Live checks that need a person at the Ubuntu (GNOME Wayland) desktop. Run from the repo:

    .venv/bin/python tools/live/odin_checks.py            # all three, in order
    .venv/bin/python tools/live/odin_checks.py replay     # or one: replay | stop | names

replay  Record 10 clicks on a test window without grabbing the mouse, then replay them with the
        grid moved; pass when every click lands on the same button (PLAN: Linux recorder).
stop    Press the stop shortcut during a running job; pass when the job is cancelled within
        100 ms of the key press (PLAN: Stop shortcut).
names   GNOME's screen-sharing and shortcut dialogs name the app "jander", not "An app".

Each check says what it will do and waits for Enter first. Results are appended to
tools/live/results.md. Nothing here types text or presses keys for you."""
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable
JANDER = [PY, "-m", "jander"]
RESULTS = Path(__file__).with_name("results.md")
STOP_KEYS = "Ctrl+Alt+End"
CLICKS = [3, 7, 1, 12, 5, 10, 2, 8, 11, 6]        # mixed order, so a lucky drift can't pass


def ask(q: str) -> str:
    try:
        return input(q).strip().lower()
    except EOFError:
        return ""


def wait_enter(what: str) -> bool:
    print(f"\n{what}")
    return ask("Press Enter to start, or type s to skip: ") != "s"


def note(check: str, ok: bool | None, detail: str) -> None:
    mark = "PASS" if ok else "skipped" if ok is None else "FAIL"
    line = f"| {datetime.now():%Y-%m-%d %H:%M} | {check} | {mark} | {detail} |"
    if not RESULTS.exists():
        RESULTS.write_text("# Live check results (odin)\n\n| When | Check | Result | Detail |\n|---|---|---|---|\n")
    with RESULTS.open("a") as f:
        f.write(line + "\n")
    print(f"\n{check}: {mark}. {detail}")


def read_log(p: Path) -> list[int]:
    return [json.loads(l)["button"] for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


# -- replay ------------------------------------------------------------------------------------
def check_replay() -> None:
    if not wait_enter("REPLAY CHECK. A test window with 12 numbered buttons opens. jander records your\n"
                      f"clicks (it watches the pointer, it doesn't grab it). Click these buttons in order:\n"
                      f"    {', '.join(map(str, CLICKS))}\n"
                      f"then press {STOP_KEYS} to stop recording. Only click inside the test window.\n"
                      "Then the window reopens with the buttons moved and jander replays the clicks by\n"
                      "itself (clicks only, no typing). Keep your hands off the mouse while it replays."):
        return note("Recorder replay", None, "skipped")
    work = Path(tempfile.mkdtemp(prefix="jander-live-"))
    log, script = work / "clicks.jsonl", work / "check.yaml"
    win = subprocess.Popen([PY, str(REPO / "tools/live/target.py"), str(log)])
    time.sleep(1.5)
    try:
        r = subprocess.run(JANDER + ["record", "--stop", STOP_KEYS.lower(), str(script)], cwd=REPO)
    finally:
        win.terminate(); win.wait(5)
    recorded = read_log(log)
    if r.returncode != 0 or not script.exists():
        return note("Recorder replay", False, f"recording failed (exit {r.returncode})")
    d = yaml.safe_load(script.read_text()) or {}
    steps = d.get("steps", [])
    safe = {"click", "double_click", "right_click", "move", "sleep", "wait", "wait_gone"}
    clicks = [s for s in steps if {"click", "double_click", "right_click"} & set(s)]
    dropped = [next(iter(s)) for s in steps if not (safe & set(s))]
    d["steps"] = [s for s in steps if safe & set(s)]                 # never replay typing or keys
    script.write_text(yaml.safe_dump(d, sort_keys=False))
    print(f"\nRecorded {len(clicks)} clicks ({recorded} landed on buttons)"
          + (f"; left out of the replay: {', '.join(dropped)}" if dropped else "") + f". Script: {script}")
    if recorded != CLICKS:
        print(f"  (you clicked {recorded}; the check compares the replay with what you clicked)")
    log.unlink(missing_ok=True)
    win = subprocess.Popen([PY, str(REPO / "tools/live/target.py"), str(log), "--offset", "90"])
    time.sleep(2)
    print("Replaying now. Hands off the mouse.")
    t0 = time.monotonic()
    try:
        r = subprocess.run(JANDER + ["play", str(script)], cwd=REPO)
    finally:
        took = time.monotonic() - t0
        time.sleep(0.5); win.terminate(); win.wait(5)
    replayed = read_log(log)
    ok = r.returncode == 0 and replayed == recorded and len(recorded) >= 10
    note("Recorder replay", ok, f"recorded {recorded}, replayed {replayed}, play exit {r.returncode}, "
                               f"{took:.1f} s; grid moved 90 px")


# -- stop shortcut -----------------------------------------------------------------------------
def client():
    sys.path.insert(0, str(REPO / "src"))
    from jander.service.client import Client, ServiceNotRunning
    try:
        c = Client(); c.call("status"); return c
    except ServiceNotRunning:
        return None


def check_stop() -> None:
    c = client()
    if c is None:
        return note("Stop shortcut", False, "the jander service isn't running (systemctl --user start "
                                            "app-io.github.reshdesu.jander.service)")
    st = c.call("status")
    if "last_stop" not in st:
        print("The running service is older than this check (it can't report the key-press time).")
        if ask("Restart it now with systemctl --user restart? [y/N] ") != "y":
            return note("Stop shortcut", None, "service not restarted")
        subprocess.run(["systemctl", "--user", "restart", "app-io.github.reshdesu.jander.service"])
        time.sleep(3); c = client(); st = c.call("status") if c else {}
    sc = [s for s in (st.get("shortcuts") or []) if s.get("id") == "stop"]
    print(f"Stop shortcut as the service sees it: {sc or 'not registered'}")
    if sc and not sc[0].get("ready"):
        print("Not ready yet. If GNOME shows a dialog about keyboard shortcuts for jander, allow it.")
    if not wait_enter(f"STOP CHECK. jander starts a harmless 60 second wait job. When the terminal says\n"
                      f"NOW, press {STOP_KEYS} once."):
        return note("Stop shortcut", None, "skipped")
    before = st.get("stops", 0)
    job = c.call("submit", kind="sleep", params={"seconds": 60})
    time.sleep(1)
    print(f"NOW: press {STOP_KEYS}.")
    end = time.monotonic() + 30
    while time.monotonic() < end:
        st = c.call("status")
        if st.get("stops", 0) > before:
            break
        time.sleep(0.05)
    else:
        c.call("cancel", id=job["id"])
        return note("Stop shortcut", False, "no press reached jander in 30 s (dialog not allowed, or "
                                            "the key is taken by something else?)")
    time.sleep(0.3)
    j, stop = c.call("job", id=job["id"]), st["last_stop"]
    key_ms = stop.get("key_to_jander_ms")
    cancel_ms = (j["finished"] - stop["at"]) * 1000 if j.get("finished") else None
    if j["state"] != "cancelled" or cancel_ms is None:
        return note("Stop shortcut", False, f"press arrived but the job is {j['state']}")
    total = cancel_ms + (key_ms or 0)
    ok = total <= 100
    key = f"{key_ms} ms" if key_ms is not None else "unknown (GNOME sent no timestamp)"
    note("Stop shortcut", ok, f"key to jander {key}, jander to job cancelled {cancel_ms:.0f} ms, "
                              f"total {total:.0f} ms (goal 100 ms)")


# -- dialog names ------------------------------------------------------------------------------
def check_names() -> None:
    if wait_enter("NAMES CHECK, part 1: screen sharing. jander forgets its saved screen-sharing grant and\n"
                  "asks again by taking one screenshot, so GNOME shows its sharing dialog. Read what the\n"
                  "dialog calls the app, then allow it (choose your screens as usual)."):
        subprocess.run(JANDER + ["forget"], cwd=REPO)
        shot = Path(tempfile.mkdtemp(prefix="jander-live-")) / "shot.png"
        r = subprocess.run(JANDER + ["shot", str(shot)], cwd=REPO)
        a = ask("Did the sharing dialog name the app \"jander\"? [y/n] ")
        note("Share dialog name", a == "y" if a in ("y", "n") else None,
             f"answer {a or 'none'}; shot exit {r.returncode}")
    else:
        note("Share dialog name", None, "skipped")
    a = ask("\nNAMES CHECK, part 2: when GNOME asked about jander's keyboard shortcuts (the stop key),\n"
            "did that dialog name the app \"jander\"? [y/n, or Enter if you don't remember] ")
    note("Shortcut dialog name", a == "y" if a in ("y", "n") else None, f"answer {a or 'not remembered'}")


CHECKS = {"replay": check_replay, "stop": check_stop, "names": check_names}


def main(argv: list[str]) -> int:
    names = argv or list(CHECKS)
    bad = [n for n in names if n not in CHECKS]
    if bad:
        print(__doc__); return 2
    for n in names:
        CHECKS[n]()
    print(f"\nResults: {RESULTS}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
