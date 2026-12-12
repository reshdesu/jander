"""The service process: listens for front doors and runs their jobs."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from multiprocessing import AuthenticationError
from multiprocessing.connection import Listener
from pathlib import Path
from typing import Any, Callable

from .. import __version__
from .jobs import Cancelled, Job, JobQueue, JobState
from .presence import Presence, TrackedBackend, default_idle_source
from .transport import authkey, endpoint


def _pid_alive(pid: int) -> bool:
    """Is that process still running? (On Windows os.kill(pid, 0) would send Ctrl+C, so ask the
    kernel for the process's exit code instead.)"""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True


def _yaml(path) -> Path:
    p = Path(path)
    if p.suffix.lower() not in (".yaml", ".yml"):
        raise ValueError(f"{p.name} isn't a script")
    return p


class Service:
    """One per user. ``backend`` names the screen backend screen jobs use (``auto`` = portal on
    Linux, Windows backend on Windows); it is opened lazily on the first screen job and kept, so
    the user's screen-sharing approval is asked for once and shared by every front door."""

    def __init__(self, backend: str = "auto", *, debug_dir: str | None = None,
                 presence: Presence | None = None, schedules: bool = True,
                 stop_shortcut: str | None = None, hotkeys: bool = False,
                 desktop_opener=None, desktops_config=None, runs_dir=None, scripts_folder=None):
        self.backend_name = backend
        self.presence = presence if presence is not None else Presence(
            None if backend == "fake" else default_idle_source())
        self.debug_dir = debug_dir
        self.queue = JobQueue()
        self.started = time.time()
        self._bot = None
        self._bot_lock = threading.Lock()
        self._listener: Listener | None = None
        self._stop = threading.Event()
        self._methods: dict[str, Callable[..., Any]] = {
            "ping": lambda: "pong",
            "status": self.status,
            "submit": self.submit,
            "jobs": lambda: [j.info() for j in self.queue.list()],
            "job": lambda id: self.queue.get(int(id)).info(),
            "wait": lambda id, timeout=None: self.queue.wait(int(id), timeout).info(),
            "cancel": lambda id: self.queue.cancel(int(id)).info(),
            "stop_all": self.stop_all,
            "shutdown": self.shutdown,
        }
        self._register_builtin_kinds()
        from .schedule import Scheduler
        self.scheduler = Scheduler(lambda kind, params, desktop: self.queue.submit(kind, params, desktop))
        self._schedules_on = schedules
        self.stop_shortcut_combo = stop_shortcut
        self._hotkeys_on = hotkeys
        self.shortcut = None
        self.hotkeys, self.hotkey_errors = [], {}
        self.stops: list[dict] = []               # each stop-shortcut press: when, jobs cancelled
        # agents (MCP): the stop shortcut holds their input until the person resumes it
        self.agents_held: float | None = None     # time of the stop press, or None
        self.agent_last: dict | None = None       # last agent action: name, op, at
        self._methods["agents_resume"] = self.agents_resume
        self._methods["schedules"] = self.scheduler.info
        self._methods["hotkeys"] = self.hotkeys_info
        # what the tray and edge tab show: a recording in another process, the portal's yes/no
        self.recording: dict | None = None        # {"since", "pid"} while `jander record` runs
        self._rec_cmds: list[str] = []            # panel asks (pause, resume, undo, stop) for the recorder
        self.asking_permission = False            # opening the screen (portal dialog may be up)
        self.missed_screens: list[str] = []       # screens not shared in the portal dialog
        self._methods["recording"] = self.set_recording
        self._methods["recording_sync"] = self.recording_sync
        self._methods["recording_cmd"] = self.recording_cmd
        self._methods["panel_rects"] = self.set_panel_rects
        self.panel_rects: list[list[int]] = []    # the edge tab and panel on screen: clicks there aren't steps
        # private desktops: invisible screens with their own mouse and keys (opt-in)
        from ..runs import Runs
        self.runs = Runs(runs_dir)
        self.scripts_folder = scripts_folder
        self._methods.update({
            "scripts_list": self.scripts_list, "script_detail": self.script_detail,
            "script_failure": lambda path: self.runs.failure(_yaml(path)),
            "script_fix": lambda path, kind: self.runs.fix(_yaml(path), kind),
            "script_undo": lambda path: self.runs.undo(_yaml(path)),
            "script_new": self.script_new,
        })
        from ..desktops import Desktops
        self.desktops = Desktops(debug_dir=debug_dir, runs=self.runs, **({"opener": desktop_opener} if desktop_opener else {}),
                                 **({"config": desktops_config} if desktops_config else {}))
        D = self.desktops
        self._methods.update({
            "desktops": D.status, "desktops_on": lambda on: D.set_on(bool(on)),
            "desktop_new": lambda script, size=(1920, 1080): D.new(script, size),
            "desktop_pause": D.pause, "desktop_resume": D.resume, "desktop_close": D.close,
            "desktop_take_over": D.take_over, "desktop_give_back": D.give_back,
            "desktop_frame": D.frame, "desktop_input": D.input,
            "desktop_rerun": lambda id, start=0: D.rerun(id, int(start)),
        })

    # -- scripts (the window's Scripts page) ----------------------------------------------------
    def _folder(self) -> Path:
        from ..mcp import scripts_dir
        return Path(self.scripts_folder) if self.scripts_folder else scripts_dir()

    def scripts_list(self) -> dict:
        """Every script with its step count and how its last run went."""
        from ..mcp import list_scripts
        from ..script import Script
        out = list_scripts(self._folder())
        for s in out["scripts"]:
            try:
                s["steps"] = len(Script.load(s["path"]).steps)
            except Exception:  # noqa: BLE001  (a script being edited may not parse)
                s["steps"] = None
            s["last"] = self.runs.last(s["path"])
        return out

    def script_detail(self, path: str) -> dict:
        from ..runs import script_detail
        return {**script_detail(_yaml(path)), "last": self.runs.last(path)}

    def script_new(self) -> str:
        """New script: an empty file to edit as text."""
        folder = self._folder()
        folder.mkdir(parents=True, exist_ok=True)
        n = 1
        while (folder / f"new-script-{n}.yaml").exists():
            n += 1
        p = folder / f"new-script-{n}.yaml"
        p.write_text("jander: 1\nsteps: []\n")
        return str(p)

    # -- jobs ---------------------------------------------------------------------------------
    def bot(self):
        with self._bot_lock:
            if self._bot is None:
                from ..actions import Bot
                from ..backends import open_backend
                self.asking_permission = True
                try:
                    backend = open_backend(self.backend_name)
                finally:
                    self.asking_permission = False
                self._bot = Bot(TrackedBackend(backend, self.presence), debug_dir=self.debug_dir)
                self.missed_screens = self._missed(backend)
            return self._bot

    @staticmethod
    def _missed(backend) -> list[str]:
        """Screens the person didn't share in the portal dialog (Linux); named in status and doctor."""
        if type(backend).__name__ != "PortalBackend":
            return []
        from ..screens import missed, os_screens
        try:
            return missed([m.rect for m in backend.monitors()], os_screens())
        except Exception:  # noqa: BLE001
            return []

    def _register_builtin_kinds(self) -> None:
        def sleep(job: Job):                       # for tests and demos: a cancellable wait
            end = time.monotonic() + float(job.params.get("seconds", 1))
            while time.monotonic() < end:
                job.check()
                time.sleep(0.01)
            return "slept"

        def play(job: Job):                        # run a YAML script on this desktop
            from ..script import Script
            script = Script.load(job.params["path"])
            self._agent_gate(job)
            bot = self.bot()
            bot.gate = lambda: self._step_gate(job)    # also inside long waits and recorded delays
            rec = self.runs.begin(job.params["path"], len(script.steps))
            try:
                script.run(bot, log=job.log.append, check=lambda: self._step_gate(job),
                           on_step=lambda i, st: self.runs.step(rec, i, st), start=int(job.params.get("start", 0)))
            except Cancelled:
                self.runs.end(rec, "idle")
                raise
            except Exception as e:
                self.runs.fail(rec, e, script)
                raise
            self.runs.end(rec, "done")
            return {"steps": len(script.steps)}

        def agent(job: Job):                       # one MCP action: screenshot, find, click, type...
            from ..mcp import run_op
            self._agent_gate(job)
            self._step_gate(job)
            self._agent_gate(job)                  # a stop may have come while paused
            return run_op(self.bot(), job.params, check=job.check)

        self.queue.register("sleep", sleep, screen=False)
        self.queue.register("screen-sleep", sleep, screen=True)
        self.queue.register("play", play, screen=True)
        self.queue.register("agent", agent, screen=True)

    HELD = ("agent input is on hold: the person pressed the stop shortcut. "
            "Only they can resume it (jander agents resume)")

    def _agent_gate(self, job: Job) -> None:
        """Agent jobs: refuse while held by the stop shortcut; note who is driving."""
        name = job.params.get("agent")
        if not name:
            return
        if self.agents_held is not None:
            raise PermissionError(self.HELD)
        self.agent_last = {"name": name, "op": job.params.get("op", job.kind), "at": time.time()}

    def agents_resume(self) -> bool:
        """The person lets agents drive again after a stop. Returns whether input was on hold."""
        was, self.agents_held = self.agents_held is not None, None
        return was

    def _step_gate(self, job: Job) -> None:
        """Before each screen step: stop if cancelled; wait while the person uses the computer."""
        job.check()

        def pause():
            job.state = JobState.PAUSED
            job.log.append("paused: you're using the computer")

        def resume():
            job.state = JobState.RUNNING
            job.log.append("resumed")

        self.presence.wait_until_away(check=job.check, on_pause=pause, on_resume=resume)

    def start_shortcuts(self, stop_combo: str | None, hotkeys: bool = True, folder=None, wait: float = 0.5):
        """Register the stop shortcut and the person's hotkeys (one YAML file each). On GNOME the
        first time shows the portal's own dialog listing them; that's answered later, so this
        doesn't wait for it."""
        from .hotkeys import Shortcuts, load_hotkeys

        sc = Shortcuts()
        if stop_combo:
            sc.add("stop", stop_combo, "Stop jander (cancel all jobs)", self.stop_pressed)
        self.hotkeys, self.hotkey_errors = (load_hotkeys(folder, {stop_combo: "the stop shortcut"} if stop_combo else None)
                                            if hotkeys else ([], {}))
        for h in self.hotkeys:
            def run(h=h):
                self.queue.submit(h.job, h.params, h.desktop)
            sc.add(f"hk-{h.name}", h.keys, f"jander: {h.name}", run)
        self.shortcut = sc
        sc.start(timeout=wait)
        return sc

    def start_stop_shortcut(self, combo: str, wait: float = 0.5):
        return self.start_shortcuts(combo, hotkeys=False, wait=wait)

    def hotkeys_info(self) -> dict:
        from .hotkeys import hotkeys_dir
        return {"folder": str(hotkeys_dir()),
                "shortcuts": [] if self.shortcut is None else self.shortcut.info(),
                "errors": self.hotkey_errors}

    def stop_all(self) -> int:
        """Cancel every job and close every private desktop; a recording stops and saves."""
        if self.recording is not None:
            self._rec_cmds.append("stop")
        return self.queue.stop_all() + self.desktops.stop_all()

    def stop_pressed(self) -> int:
        """The person pressed the stop shortcut: cancel every job and hold agent input."""
        n = self.stop_all()
        self.agents_held = time.time()
        delay = None if self.shortcut is None else self.shortcut.delay_ms.get("stop")
        self.stops.append({"at": self.agents_held, "cancelled": n, "key_to_jander_ms": delay})
        return n

    def set_recording(self, on: bool, pid: int | None = None, name: str | None = None) -> dict | None:
        """`jander record` says when it starts and stops, so the tray and tab show Recording."""
        self.recording = {"since": time.time(), "pid": pid, "name": name, "steps": [], "count": 0,
                          "paused": False} if on else None
        self._rec_cmds: list[str] = []
        return self.recording

    REC_SHOWN = 50                                # the panel lists the last steps only

    def recording_sync(self, steps: list[dict], paused: bool = False) -> dict:
        """The recorder sends what it captured; gets back what the panel asked for since, and
        where the tab and panel are (clicks on jander itself are not steps)."""
        r = self.recording
        if r is None:
            return {"cmds": [], "ignore": self.panel_rects}
        r.update(steps=steps[-self.REC_SHOWN:], count=len(steps), paused=paused)
        cmds, self._rec_cmds = self._rec_cmds, []
        return {"cmds": cmds, "ignore": self.panel_rects}

    def set_panel_rects(self, rects: list[list[int]]) -> bool:
        """The UI says where its tab and open panel are, in desktop coordinates."""
        self.panel_rects = [list(map(int, r)) for r in rects][:4]
        return True

    def recording_cmd(self, cmd: str) -> bool:
        """From the panel: pause, resume, undo or stop (Stop and save)."""
        if cmd not in ("pause", "resume", "undo", "stop") or self.recording is None:
            return False
        self._rec_cmds.append(cmd)
        return True

    def submit(self, kind: str, params: dict | None = None, desktop: str = "local") -> dict:
        if (params or {}).get("agent") and self.agents_held is not None:
            raise PermissionError(self.HELD)
        return self.queue.submit(kind, params, desktop).info()

    def status(self) -> dict:
        jobs = self.queue.list()
        return {"version": __version__, "pid": os.getpid(), "started": self.started,
                "backend": self.backend_name, "screen_open": self._bot is not None,
                "kinds": self.queue.kinds(),
                "queued": sum(j.state.value == "queued" for j in jobs),
                "running": sum(j.state.value == "running" for j in jobs),
                "paused": sum(j.state.value == "paused" for j in jobs),
                "person_active": self.presence.person_active(),
                "agents": {"held": self.agents_held is not None, "last": self.agent_last,
                           "driving": next((j.params["agent"] for j in jobs if j.params.get("agent")
                                            and j.state.value in ("running", "paused")), None)},
                "shortcuts": None if self.shortcut is None else self.shortcut.info(),
                "stops": len(self.stops),
                "last_stop": self.stops[-1] if self.stops else None,
                "recording": self._recording_alive(),
                "asking_permission": self.asking_permission,
                "missed_screens": self.missed_screens,
                "last_finished": self._last_finished(jobs),
                "desktops": self._desktops_summary()}

    def _desktops_summary(self) -> dict:
        """For the edge panel row and the tab: how many desktops, by state."""
        n: dict = {}
        for d in self.desktops.status()["desktops"]:
            key = "error" if d["state"] == "error" else d["state"]
            n[key] = n.get(key, 0) + 1
        return {"open": sum(n.values()), **n}

    def _recording_alive(self) -> dict | None:
        r = self.recording
        if r and r.get("pid") and not _pid_alive(int(r["pid"])):   # a recorder that crashed never said stop
            self.recording = r = None
        return r

    @staticmethod
    def _last_finished(jobs) -> dict | None:
        done = [j for j in jobs if j.finished and j.state.value in ("done", "failed")]
        if not done:
            return None
        j = max(done, key=lambda j: j.finished)
        return {"id": j.id, "kind": j.kind, "state": j.state.value, "finished": j.finished,
                "error": j.error}

    # -- serving ------------------------------------------------------------------------------
    def serve(self, ready: threading.Event | None = None) -> None:
        address, family = endpoint()
        if family == "AF_UNIX" and os.path.exists(address):
            from .client import Client, ServiceNotRunning
            try:
                Client(timeout=0.5).call("ping")
                raise RuntimeError("the jander service is already running")
            except ServiceNotRunning:
                os.unlink(address)                 # stale socket from a crash
        old = os.umask(0o177) if family == "AF_UNIX" else None
        try:
            self._listener = Listener(address, family, authkey=authkey(create=True))
        finally:
            if old is not None:
                os.umask(old)
        if family == "AF_UNIX":
            os.chmod(address, 0o600)
        if self._schedules_on:
            self.scheduler.start()
        if self.stop_shortcut_combo or self._hotkeys_on:
            self.start_shortcuts(self.stop_shortcut_combo, hotkeys=self._hotkeys_on)
        if ready:
            ready.set()
        try:
            while not self._stop.is_set():
                try:
                    conn = self._listener.accept()
                except (OSError, EOFError, AuthenticationError):
                    if self._stop.is_set():
                        break
                    continue                       # failed handshake (wrong key): ignore
                threading.Thread(target=self._handle, args=(conn,), daemon=True).start()
        finally:
            self._cleanup()

    def _handle(self, conn) -> None:
        with conn:
            while True:
                try:
                    raw = conn.recv_bytes()
                except (EOFError, OSError):
                    return
                try:
                    req = json.loads(raw)
                    fn = self._methods[req["method"]]
                    resp = {"id": req.get("id"), "result": fn(**req.get("params", {}))}
                except KeyError as e:
                    resp = {"id": None, "error": f"not found: {e}"}
                except Exception as e:  # noqa: BLE001
                    resp = {"id": None, "error": f"{type(e).__name__}: {e}"}
                try:
                    conn.send_bytes(json.dumps(resp, default=str).encode())
                except (OSError, EOFError):
                    return

    def shutdown(self) -> str:
        self._stop.set()
        if self.shortcut:
            self.shortcut.stop()
        self.scheduler.stop()
        self.queue.shutdown()
        self.desktops.shutdown()
        # unblock accept() by connecting once
        threading.Thread(target=self._poke, daemon=True).start()
        return "bye"

    def _poke(self) -> None:
        time.sleep(0.05)
        try:
            from .client import Client
            Client(timeout=0.5).call("ping")
        except Exception:  # noqa: BLE001
            pass

    def _cleanup(self) -> None:
        if self._listener is not None:
            try:
                self._listener.close()
            except OSError:
                pass
        if self._bot is not None:
            try:
                self._bot.close()
            except Exception:  # noqa: BLE001
                pass
        address, family = endpoint()
        from .transport import key_file
        for f in ([address] if family == "AF_UNIX" else []) + [str(key_file())]:
            try:
                os.unlink(f)
            except OSError:
                pass
