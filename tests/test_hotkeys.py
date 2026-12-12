"""Stop shortcut: combo parsing everywhere; the real RegisterHotKey path on the Windows CI desktop."""
import os
import sys
import time

import pytest

from jander.service import hotkeys as H


def test_parse_and_formats():
    assert H.parse_combo("Ctrl+Alt+End") == (frozenset({"ctrl", "alt"}), "end")
    assert H.parse_combo("control + win + escape") == (frozenset({"ctrl", "super"}), "esc")
    assert H.portal_trigger("ctrl+alt+end") == "CTRL+ALT+End"
    assert H.portal_trigger("super+shift+f9") == "SHIFT+LOGO+F9"
    assert H.win_hotkey("ctrl+alt+end") == (0x2 | 0x1 | 0x4000, 0x23)
    for bad in ("end", "ctrl+alt", "ctrl+a+b"):
        with pytest.raises(ValueError):
            H.parse_combo(bad)


live = pytest.mark.skipif(sys.platform != "win32" or os.environ.get("JANDER_WINDOWS_LIVE") != "1",
                          reason="needs a Windows desktop session")


def _press(combo):
    from jander.backends.windows import WindowsBackend
    mods, key = H.parse_combo(combo)
    be = WindowsBackend()
    names = [m for m in ("ctrl", "alt", "shift") if m in mods]
    for n in names:
        be.key(n, True)
    t = time.monotonic()
    be.key(key, True)
    be.key(key, False)
    for n in reversed(names):
        be.key(n, False)
    be.close()
    return t


@live
def test_windows_hotkey_fires_fast():
    hits = []
    sc = H.StopShortcut(lambda: hits.append(time.monotonic()))
    assert sc.start(), sc.error
    try:
        t = _press(H.DEFAULT_STOP)
        deadline = time.monotonic() + 2
        while not hits and time.monotonic() < deadline:
            time.sleep(0.005)
        assert hits, "hotkey never fired"
        print(f"stop shortcut latency: {(hits[0] - t) * 1000:.1f} ms")
        assert hits[0] - t < 0.1
    finally:
        sc.stop()


@live
def test_service_stop_shortcut_cancels_running_job():
    from jander.service import Service
    from jander.service.jobs import JobState
    svc = Service("fake", schedules=False)
    svc.start_stop_shortcut(H.DEFAULT_STOP, wait=5)
    try:
        assert svc.shortcut.error is None
        job = svc.queue.submit("screen-sleep", {"seconds": 10})
        while job.state != JobState.RUNNING:
            time.sleep(0.005)
        t = _press(H.DEFAULT_STOP)
        svc.queue.wait(job.id, 2)
        assert job.state == JobState.CANCELLED
        took = job.finished - (time.time() - (time.monotonic() - t))
        print(f"press to cancelled: {took * 1000:.1f} ms")
        assert took < 0.1
        assert svc.stops and svc.stops[0]["cancelled"] >= 1
    finally:
        svc.shortcut.stop()
        svc.queue.shutdown()


def test_hotkey_files(tmp_path):
    (tmp_path / "lookup.yaml").write_text("keys: ctrl+alt+g\njob: play\nparams: {path: ~/x.yaml}\n")
    (tmp_path / "clash.yaml").write_text("keys: Ctrl+Alt+End\njob: play\n")       # the stop key
    (tmp_path / "zdupe.yaml").write_text("keys: alt+ctrl+g\njob: sleep\n")          # same as lookup
    (tmp_path / "off.yaml").write_text("keys: ctrl+alt+h\njob: sleep\nenabled: false\n")
    (tmp_path / "bad.yaml").write_text("keys: g\njob: play\n")
    (tmp_path / "nojob.yaml").write_text("keys: ctrl+alt+j\n")
    good, bad = H.load_hotkeys(tmp_path, {H.DEFAULT_STOP: "the stop shortcut"})
    assert [h.name for h in good] == ["lookup"]
    assert good[0].params["path"].endswith("x.yaml") and "~" not in good[0].params["path"]
    assert "stop shortcut" in bad["clash.yaml"] and "lookup" in bad["zdupe.yaml"]
    assert "modifier" in bad["bad.yaml"] and "job" in bad["nojob.yaml"]
    assert "off.yaml" not in bad


@live
def test_windows_custom_hotkey_starts_a_job(tmp_path):
    from jander.service import Service
    (tmp_path / "nap.yaml").write_text("keys: ctrl+alt+f9\njob: sleep\nparams: {seconds: 0.05}\n")
    svc = Service("fake", schedules=False)
    sc = svc.start_shortcuts(H.DEFAULT_STOP, folder=tmp_path, wait=5)
    try:
        assert not sc.errors, sc.errors
        assert {i["keys"] for i in svc.hotkeys_info()["shortcuts"]} == {H.DEFAULT_STOP, "ctrl+alt+f9"}
        _press("ctrl+alt+f9")
        deadline = time.monotonic() + 2
        while not svc.queue.list() and time.monotonic() < deadline:
            time.sleep(0.005)
        jobs = svc.queue.list()
        assert jobs and jobs[0].kind == "sleep"
    finally:
        sc.stop()
        svc.queue.shutdown()


def test_press_delay_from_the_system_timestamp():
    import time
    from jander.service.hotkeys import Shortcuts
    hit = []
    sc = Shortcuts(); sc.add("stop", "ctrl+alt+end", "Stop", lambda: hit.append(1))
    sc._fire("stop", int(time.monotonic() * 1000) - 40)
    assert hit == [1] and 35 <= sc.delay_ms["stop"] < 1000
    sc._fire("stop", 5)                            # another clock: no delay claimed
    assert "stop" not in sc.delay_ms
    sc._fire("stop", int(time.monotonic() * 1000)); sc._fire("stop")
    assert "stop" not in sc.delay_ms
