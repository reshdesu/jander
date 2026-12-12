"""System-wide shortcuts: the stop shortcut, and the person's own hotkeys that start jobs.

    # ~/.config/jander/hotkeys/lookup.yaml   (Windows: %APPDATA%\\jander\\hotkeys)
    keys: ctrl+alt+g              # at least one modifier plus one key
    job: play                     # any job kind
    params: {path: ~/jander/lookup.yaml}
    desktop: local                # optional
    enabled: true                 # optional

The stop shortcut cancels every job. 
Default Ctrl+Alt+End ("end the run"): free on Windows and on stock GNOME (Ctrl+Alt+Esc is
GNOME's cycle-panels). Windows uses RegisterHotKey on a thread with its own message loop.
Linux uses the GlobalShortcuts portal: GNOME shows its own dialog the first time so the person
sees and can change the key (never silent), then sends ``Activated`` while jander runs.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

DEFAULT_STOP = "ctrl+alt+end"
MODS = ("ctrl", "alt", "shift", "super")
_ALIASES = {"control": "ctrl", "win": "super", "logo": "super", "meta": "super", "escape": "esc"}


def parse_combo(combo: str) -> tuple[frozenset[str], str]:
    """'Ctrl+Alt+End' -> ({'ctrl', 'alt'}, 'end'). Exactly one non-modifier key."""
    parts = [_ALIASES.get(p.strip().lower(), p.strip().lower()) for p in combo.split("+") if p.strip()]
    mods = frozenset(p for p in parts if p in MODS)
    keys = [p for p in parts if p not in MODS]
    if len(keys) != 1:
        raise ValueError(f"a shortcut needs exactly one key besides modifiers: {combo!r}")
    if not mods:
        raise ValueError(f"a system-wide shortcut needs at least one modifier: {combo!r}")
    return mods, keys[0]


# xdg "shortcuts" spec: modifiers CTRL ALT SHIFT LOGO, then an xkb keysym name
_PORTAL_MOD = {"ctrl": "CTRL", "alt": "ALT", "shift": "SHIFT", "super": "LOGO"}
_KEYSYM_NAME = {"end": "End", "home": "Home", "esc": "Escape", "pause": "Pause", "delete": "Delete",
                "insert": "Insert", "pageup": "Page_Up", "pagedown": "Page_Down", "space": "space",
                "enter": "Return", "tab": "Tab", "backspace": "BackSpace"}


def portal_trigger(combo: str) -> str:
    mods, key = parse_combo(combo)
    name = _KEYSYM_NAME.get(key) or (key.upper() if key.startswith("f") and key[1:].isdigit() else key)
    return "+".join([_PORTAL_MOD[m] for m in MODS if m in mods] + [name])


def win_hotkey(combo: str) -> tuple[int, int]:
    """(RegisterHotKey modifiers incl. MOD_NOREPEAT, virtual-key code)."""
    from .. import keys as K
    bits = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "super": 0x8}
    mods, key = parse_combo(combo)
    return sum(bits[m] for m in mods) | 0x4000, K.vk_code(key)


def hotkeys_dir() -> Path:
    if os.environ.get("JANDER_HOTKEYS_DIR"):
        return Path(os.environ["JANDER_HOTKEYS_DIR"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "jander" / "hotkeys"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "jander" / "hotkeys"


class HotkeyError(ValueError):
    pass


@dataclass
class Hotkey:
    name: str
    keys: str
    job: str
    params: dict = field(default_factory=dict)
    desktop: str = "local"
    enabled: bool = True

    @classmethod
    def parse(cls, text: str, name: str) -> "Hotkey":
        d = yaml.safe_load(text) or {}
        if not isinstance(d, dict) or "keys" not in d or "job" not in d:
            raise HotkeyError("a hotkey needs 'keys:' and 'job:'")
        try:
            parse_combo(str(d["keys"]))
        except ValueError as e:
            raise HotkeyError(str(e)) from e
        params = dict(d.get("params") or {})
        if "path" in params:
            params["path"] = os.path.expanduser(str(params["path"]))
        return cls(name=str(d.get("name", name)), keys=str(d["keys"]), job=str(d["job"]), params=params,
                   desktop=str(d.get("desktop", "local")), enabled=bool(d.get("enabled", True)))


def load_hotkeys(folder: Path | None = None, reserved: dict[str, str] | None = None
                 ) -> tuple[list[Hotkey], dict[str, str]]:
    """Every enabled hotkey in the folder, plus {file: error} for bad files and clashes
    (two files on one combo, or a file on a reserved combo such as the stop shortcut)."""
    folder = folder or hotkeys_dir()
    taken = {parse_combo(c): who for c, who in (reserved or {}).items()}
    good, bad = [], {}
    if not folder.is_dir():
        return good, bad
    for f in sorted(folder.glob("*.y*ml")):
        try:
            h = Hotkey.parse(f.read_text(), f.stem)
        except (HotkeyError, yaml.YAMLError, OSError) as e:
            bad[f.name] = str(e)
            continue
        if not h.enabled:
            continue
        combo = parse_combo(h.keys)
        if combo in taken:
            bad[f.name] = f"{h.keys} is already used by {taken[combo]}"
            continue
        taken[combo] = h.name
        good.append(h)
    return good, bad


class Shortcuts:
    """Registers several system-wide shortcuts and calls each one's callback when pressed.

    ``add(id, combo, description, callback)`` before ``start()``. ``start()`` waits up to
    ``timeout`` for registration; on GNOME the first registration waits for the person to answer
    the portal's dialog, so it may still be pending when ``start()`` returns. Per-shortcut
    problems land in ``errors`` (id -> reason); ``pressed`` keeps the last press time per id."""

    def __init__(self):
        self.items: dict[str, tuple[str, str, Callable[[], object]]] = {}
        self.errors: dict[str, str] = {}
        self.error: str | None = None             # the whole mechanism failed
        self.pressed: dict[str, float] = {}
        self.delay_ms: dict[str, float] = {}      # key press to jander, when the system says when it was pressed
        self.ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._impl = None

    def add(self, sid: str, combo: str, description: str, callback: Callable[[], object]) -> None:
        parse_combo(combo)
        self.items[sid] = (combo, description, callback)

    def _fire(self, sid: str, timestamp_ms: int | None = None) -> None:
        now = time.monotonic()
        self.pressed[sid] = now
        d = now * 1000 - timestamp_ms if timestamp_ms else -1   # GNOME stamps Activated in CLOCK_MONOTONIC ms
        if 0 <= d < 10_000:
            self.delay_ms[sid] = round(d, 1)
        else:
            self.delay_ms.pop(sid, None)              # no stamp, or another clock: claim nothing
        item = self.items.get(sid)
        if item is None:
            return
        try:
            item[2]()
        except Exception as e:  # noqa: BLE001
            self.errors[sid] = f"failed: {e}"

    def start(self, timeout: float = 5.0) -> bool:
        if not self.items:
            self.ready.set()
            return True
        self._impl = _WindowsHotkey(self) if sys.platform == "win32" else _PortalShortcut(self)
        self._thread = threading.Thread(target=self._impl.run, name="jander-shortcuts", daemon=True)
        self._thread.start()
        self.ready.wait(timeout)
        return self.error is None and self.ready.is_set()

    def stop(self) -> None:
        if self._impl:
            self._impl.quit()
        if self._thread:
            self._thread.join(2)

    def info(self) -> list[dict]:
        return [{"id": sid, "keys": combo, "what": desc, "ready": self.ready.is_set() and self.error is None
                 and sid not in self.errors, "error": self.errors.get(sid) or self.error}
                for sid, (combo, desc, _cb) in self.items.items()]


class StopShortcut(Shortcuts):
    """Just the stop shortcut (kept for callers that only need that)."""

    def __init__(self, on_stop: Callable[[], object], combo: str = DEFAULT_STOP):
        super().__init__()
        self.combo = combo
        self.add("stop", combo, "Stop jander (cancel all jobs)", on_stop)

    @property
    def pressed_at(self) -> float | None:
        return self.pressed.get("stop")


class _WindowsHotkey:
    WM_HOTKEY, WM_QUIT, BASE = 0x0312, 0x0012, 0x6B00

    def __init__(self, owner: Shortcuts):
        self.o = owner
        self.tid = 0

    def run(self) -> None:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32")
        self.tid = kernel32.GetCurrentThreadId()
        ids: dict[int, str] = {}
        for n, (sid, (combo, _d, _cb)) in enumerate(self.o.items.items()):
            mods, vk = win_hotkey(combo)
            if user32.RegisterHotKey(None, self.BASE + n, mods, vk):
                ids[self.BASE + n] = sid
            else:
                err = ctypes.get_last_error()
                self.o.errors[sid] = ("another app already uses this shortcut" if err == 1409
                                      else f"RegisterHotKey failed (error {err})")
        self.o.ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == self.WM_HOTKEY and msg.wParam in ids:
                    self.o._fire(ids[msg.wParam])
        finally:
            for hid in ids:
                user32.UnregisterHotKey(None, hid)

    def quit(self) -> None:
        if self.tid:
            import ctypes
            ctypes.WinDLL("user32").PostThreadMessageW(self.tid, self.WM_QUIT, 0, 0)


class _PortalShortcut:
    """GlobalShortcuts portal on its own D-Bus connection and GLib main loop."""
    IFACE = "org.freedesktop.portal.GlobalShortcuts"

    def __init__(self, owner: Shortcuts):
        self.o = owner
        self.loop = None

    def run(self) -> None:
        try:
            import gi
            gi.require_version("GLib", "2.0")
            from gi.repository import Gio, GLib
        except Exception as e:  # noqa: BLE001
            self.o.error = f"no GLib: {e}"
            self.o.ready.set()
            return
        from ..backends.portal import BUS_NAME, OBJ_PATH, register_app_id
        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        self.loop = GLib.MainLoop.new(ctx, False)
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            bus = Gio.DBusConnection.new_for_address_sync(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None, None)
            register_app_id(bus, Gio, GLib)
            sender = bus.get_unique_name().lstrip(":").replace(".", "_")

            def request(method, args_fmt, args, options):
                token = f"jander_{method.lower()}_{int(time.time() * 1000) % 10**8}"
                path = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
                box = {}

                def on_resp(_c, _s, _p, _i, _n, params):
                    box["code"], box["res"] = params.unpack()
                    self.loop.quit()

                sub = bus.signal_subscribe(BUS_NAME, "org.freedesktop.portal.Request", "Response", path,
                                           None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_resp)
                opts = dict(options, handle_token=GLib.Variant("s", token))
                bus.call_sync(BUS_NAME, OBJ_PATH, self.IFACE, method,
                              GLib.Variant(f"({args_fmt}a{{sv}})", (*args, opts)), None,
                              Gio.DBusCallFlags.NONE, -1, None)
                self.loop.run()                    # until Response (the person may take a while)
                bus.signal_unsubscribe(sub)
                if box.get("code") != 0:
                    raise RuntimeError(f"{method} refused (code {box.get('code')})")
                return box["res"]

            r = request("CreateSession", "", (), {"session_handle_token": GLib.Variant("s", "jander_keys")})
            session = r["session_handle"]
            shortcuts = [(sid, {"description": GLib.Variant("s", desc),
                                "preferred_trigger": GLib.Variant("s", portal_trigger(combo))})
                         for sid, (combo, desc, _cb) in self.o.items.items()]
            r = request("BindShortcuts", "oa(sa{sv})s", (session, shortcuts, ""), {})
            bound = {sid for sid, _props in r.get("shortcuts", [])}
            for sid in self.o.items:
                if bound and sid not in bound:
                    self.o.errors[sid] = "not bound (turned off in GNOME's dialog?)"

            def on_activated(_c, _s, _p, _i, _n, params):
                v = params.unpack()                   # (session, shortcut id, timestamp ms, options)
                self.o._fire(v[1], v[2] if len(v) > 2 and isinstance(v[2], int) else None)

            bus.signal_subscribe(BUS_NAME, self.IFACE, "Activated", OBJ_PATH, None,
                                 Gio.DBusSignalFlags.NONE, on_activated)
        except Exception as e:  # noqa: BLE001
            self.o.error = f"GlobalShortcuts: {e}"
            self.o.ready.set()
            return
        self.o.ready.set()
        self.loop.run()

    def quit(self) -> None:
        if self.loop:
            self.loop.quit()
