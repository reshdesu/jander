"""jander mcp: the stdio MCP front door."""

import base64
import io
import json
import os
import tempfile
import threading
import time
import uuid
import warnings

import cv2
import numpy as np
import pytest
from conftest import make_screen

from jander import Bot
from jander.backends import FakeBackend
from jander.mcp import Consent, McpServer, run_op


@pytest.fixture(autouse=True)
def agents_file(tmp_path, monkeypatch):
    f = tmp_path / "agents.json"
    monkeypatch.setenv("JANDER_AGENTS_FILE", str(f))
    return f


def _talk(server, *msgs):
    inp = io.StringIO("".join(json.dumps(m) + "\n" for m in msgs))
    out = io.StringIO()
    server.serve(inp, out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _init(name="Test Agent", elicit=False):
    caps = {"elicitation": {}} if elicit else {}
    return {"jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": caps, "clientInfo": {"name": name}}}


def _call(mid, name, **args):
    return {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args}}


def _text(resp):
    return resp["result"]["content"][-1]["text"]


def test_handshake_and_tool_list():
    r = _talk(McpServer(lambda *a, **k: None),
              {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
              {"jsonrpc": "2.0", "method": "notifications/initialized"},
              {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(r) == 2                                  # no reply to the notification
    assert r[0]["result"]["serverInfo"]["name"] == "jander"
    tools = {t["name"]: t for t in r[1]["result"]["tools"]}
    assert {"jander_run_script", "jander_stop_all", "jander_status", "jander_screenshot",
            "jander_find", "jander_click", "jander_type", "jander_press", "jander_drag"} <= set(tools)
    assert tools["jander_click"]["annotations"]["destructiveHint"] is True
    assert tools["jander_screenshot"]["annotations"]["readOnlyHint"] is True


def test_errors_are_reported_not_raised(tmp_path):
    Consent().set("Test Agent", True)

    def call(method, **p):
        raise ConnectionError("the jander service is not running")
    r = _talk(McpServer(call), _init(),
              _call(1, "jander_status"),
              {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nope"}},
              _call(3, "jander_run_script", path="relative.yaml"),
              {"jsonrpc": "2.0", "id": 4, "method": "bogus"},
              _call(5, "jander_click", at=[1, 2], text="Save"))
    r = r[1:]
    assert r[0]["result"]["isError"] and "not running" in _text(r[0])
    assert r[1]["error"]["code"] == -32602
    assert r[2]["result"]["isError"] and "absolute" in _text(r[2])
    assert r[3]["error"]["code"] == -32601
    assert r[4]["result"]["isError"] and "exactly one" in _text(r[4])


# -- consent ------------------------------------------------------------------------------------
def test_screen_tools_need_consent_and_say_how():
    calls = []
    r = _talk(McpServer(lambda m, **p: calls.append(m)), _init("Claude Code"),
              _call(1, "jander_status"), _call(2, "jander_click", at=[5, 5]))
    assert not r[1]["result"]["isError"]                # status needs no OK
    assert r[2]["result"]["isError"]
    assert 'jander agents allow "Claude Code"' in _text(r[2])
    assert calls == ["status"]                          # the click never reached the service


def test_consent_asked_through_elicitation_and_remembered(agents_file):
    calls = []

    def call(method, **p):
        calls.append(method)
        return {"id": 1, "state": "done", "result": {"pressed": "enter"}} if method in ("submit", "wait") else None

    inp = [_init("Claude Code", elicit=True), _call(1, "jander_press", keys="enter"),
           # the agent app answers jander's question (id jander-1) after the person clicks Accept
           {"jsonrpc": "2.0", "id": "jander-1", "result": {"action": "accept", "content": {"remember": True}}},
           _call(2, "jander_press", keys="enter")]
    r = _talk(McpServer(call), *inp)
    ask = r[1]
    assert ask["method"] == "elicitation/create" and "Claude Code" in ask["params"]["message"]
    assert "Ctrl+Alt+End" in ask["params"]["message"]
    assert not r[2]["result"]["isError"] and not r[3]["result"]["isError"]
    assert len([m for m in r if m.get("method") == "elicitation/create"]) == 1   # asked once
    assert Consent().is_allowed("Claude Code")
    assert json.loads(agents_file.read_text())["allowed"]["Claude Code"]


def test_consent_declined_blocks_for_the_session():
    r = _talk(McpServer(lambda m, **p: None), _init("Other", elicit=True), _call(1, "jander_screenshot"),
              {"jsonrpc": "2.0", "id": "jander-1", "result": {"action": "decline"}},
              _call(2, "jander_screenshot"))
    assert r[2]["result"]["isError"] and "said no" in _text(r[2])
    assert r[3]["result"]["isError"] and "said no" in _text(r[3])
    assert len([m for m in r if m.get("method") == "elicitation/create"]) == 1
    assert not Consent().is_allowed("Other")


def test_messages_during_a_question_are_handled_after_it():
    r = _talk(McpServer(lambda m, **p: {"id": 1, "state": "done", "result": {}}), _init("A", elicit=True),
              _call(1, "jander_type", text="hi"),
              {"jsonrpc": "2.0", "id": 9, "method": "ping"},          # arrives while the person decides
              {"jsonrpc": "2.0", "id": "jander-1", "result": {"action": "accept", "content": {"remember": False}}})
    ids = [m.get("id") for m in r]
    assert ids == [0, "jander-1", 1, 9]
    assert not Consent().is_allowed("A")                # accepted for this session only


# -- what each agent action does (on the fake screen) ------------------------------------------
@pytest.fixture
def bot():
    return Bot(FakeBackend(make_screen()), debug_dir=None)


def test_screenshot_op_scales_down_and_maps_back(bot):
    r = run_op(bot, {"op": "screenshot", "max_size": 640})
    img = cv2.imdecode(np.frombuffer(base64.b64decode(r["data"]), np.uint8), cv2.IMREAD_COLOR)
    assert r["mime"] == "image/png"
    assert img.shape[1] == r["image_width"] == 640 and img.shape[0] == 400
    assert r["width"] == 1280 and r["scale"] == pytest.approx(0.5)
    r = run_op(bot, {"op": "screenshot", "region": [100, 80, 200, 100]})
    assert (r["x"], r["y"], r["image_width"], r["scale"]) == (100, 80, 200, 1.0)
    r = run_op(bot, {"op": "screenshot", "format": "jpeg"})
    assert r["mime"] == "image/jpeg" and base64.b64decode(r["data"])[:2] == b"\xff\xd8"


def test_find_click_and_template_round_trip(bot, tmp_path):
    path = tmp_path / "save.png"
    saved = run_op(bot, {"op": "save_template", "region": [700, 540, 90, 36], "path": str(path)})
    assert path.exists() and saved["rect"] == [700, 540, 90, 36]
    found = run_op(bot, {"op": "find", "image": str(path)})
    m = found["matches"][0]
    assert m["score"] > 0.99 and (m["x"], m["y"]) == pytest.approx((745, 558), abs=1)
    r = run_op(bot, {"op": "click", "image": str(path)})
    assert r["clicked"] == pytest.approx([745, 558], abs=1)
    assert bot.backend.clicks()[-1][:2] == pytest.approx((745, 558), abs=1)


def test_find_reports_best_score_when_missing(bot, tmp_path):
    other = np.full((30, 30, 3), (0, 0, 255), np.uint8)
    cv2.circle(other, (15, 15), 9, (0, 255, 0), -1)
    p = tmp_path / "nope.png"
    cv2.imwrite(str(p), other)
    r = run_op(bot, {"op": "find", "image": str(p)})
    assert r["matches"] == [] and r["best"]["score"] < 0.88


def test_input_ops(bot):
    run_op(bot, {"op": "click", "at": [10, 20], "button": "right", "clicks": 2})
    run_op(bot, {"op": "press", "keys": "ctrl+s"})
    run_op(bot, {"op": "drag", "start": [0, 0], "end": [100, 50]})
    run_op(bot, {"op": "scroll", "dy": 3, "at": [5, 5]})
    ev = bot.backend.events
    assert ("button", "right", True) in ev and ("key", "ctrl", True) in ev
    assert ev[-1] == ("scroll", 0, 3)
    assert ("move", 100.0, 50.0) in ev


def test_typing_stops_between_chunks(bot):
    seen = []

    def check():
        if len(seen) == 2:
            raise RuntimeError("stopped")
        seen.append(1)
    with pytest.raises(RuntimeError):
        run_op(bot, {"op": "type", "text": "x" * 100}, check=check)
    typed = "".join(e[1] for e in bot.backend.events if e[0] == "type")
    assert len(typed) == 32                             # two 16-character chunks, then the stop


# -- through the real service -------------------------------------------------------------------
@pytest.fixture
def service(tmp_path, monkeypatch):
    from jander.service import Service
    monkeypatch.setenv("JANDER_RUNTIME_DIR", tempfile.mkdtemp(prefix="gsk"))
    monkeypatch.setenv("JANDER_PIPE_TAG", "-" + uuid.uuid4().hex[:8])
    monkeypatch.setenv("JANDER_SCHEDULES_DIR", str(tmp_path / "schedules"))
    svc = Service("fake", debug_dir=os.path.join(tmp_path, "debug"))
    ready = threading.Event()
    t = threading.Thread(target=svc.serve, args=(ready,), daemon=True)
    t.start()
    assert ready.wait(5)
    yield svc
    svc.shutdown()
    t.join(5)


def test_run_script_through_the_real_service(service, tmp_path):
    Consent().set("Test Agent", True)
    script = tmp_path / "s.yaml"
    script.write_text("steps:\n  - click: [10, 20]\n")
    r = _talk(McpServer(), _init(), _call(1, "jander_run_script", path=str(script), wait=True, timeout=10),
              _call(2, "jander_jobs"))
    job = json.loads(_text(r[1]))
    assert job["state"] == "done", job
    jobs = json.loads(_text(r[2]))
    assert jobs[0]["kind"] == "play" and jobs[0]["params"]["agent"] == "Test Agent"


def test_screen_tools_through_the_service_and_the_stop_shortcut(service):
    from jander.service import Client
    Consent().set("Test Agent", True)
    r = _talk(McpServer(), _init(), _call(1, "jander_screenshot", max_size=800),
              _call(2, "jander_click", at=[30, 40]), _call(3, "jander_status"))
    shot = r[1]["result"]["content"]
    assert shot[0]["type"] == "image" and shot[0]["mimeType"] == "image/png"
    meta = json.loads(shot[1]["text"])
    assert meta["image_width"] == 800 and "desktop point" in meta["how"]
    assert json.loads(_text(r[2]))["clicked"] == [30, 40]
    status = json.loads(_text(r[3]))
    assert status["agents"]["last"]["name"] == "Test Agent" and status["agents"]["last"]["op"] == "click"
    assert not status["agents"]["held"]

    service.stop_pressed()                              # the person presses Ctrl+Alt+End
    r = _talk(McpServer(), _init(), _call(1, "jander_click", at=[1, 1]), _call(2, "jander_run_script",
              path=os.path.abspath(__file__)), _call(3, "jander_status"))
    assert r[1]["result"]["isError"] and "on hold" in _text(r[1])
    assert r[2]["result"]["isError"] and "on hold" in _text(r[2])
    assert json.loads(_text(r[3]))["agents"]["held"]
    assert _talk(McpServer(), _init(), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]
    # an agent has no tool to resume; the person does it (jander agents resume)
    with Client() as c:
        assert c.call("agents_resume") is True
    r = _talk(McpServer(), _init(), _call(1, "jander_click", at=[2, 2]))
    assert not r[1]["result"]["isError"]


def test_stop_cancels_a_running_agent_job(service):
    from jander.service import Client
    with Client() as c:
        job = c.call("submit", kind="agent", params={"op": "type", "text": "x" * 4000, "agent": "A"})
        c.call("wait", id=job["id"], timeout=10)      # finished before Stop (slow CI runners)
    # typing on the fake backend is instant, so hold the screen with a slow job first
    with Client() as c:
        slow = c.call("submit", kind="screen-sleep", params={"seconds": 5})
        queued = c.call("submit", kind="agent", params={"op": "press", "keys": "enter", "agent": "A"})
        time.sleep(0.1)
        service.stop_pressed()
        assert c.call("wait", id=slow["id"], timeout=5)["state"] == "cancelled"
        last = c.call("status")["last_stop"]                # the live check reads this
        assert last["cancelled"] >= 1 and "key_to_jander_ms" in last
        assert c.call("wait", id=queued["id"], timeout=5)["state"] in ("cancelled", "failed")
        assert c.call("job", id=job["id"])["state"] == "done"


def test_timings_through_the_service(service):
    """Real round trips: agent -> jander mcp -> service -> fake screen -> back."""
    Consent().set("Test Agent", True)
    server = McpServer()
    server.agent = "Test Agent"
    for op, args in (("jander_press", {"keys": "shift"}), ("jander_click", {"at": [5, 5]}),
                     ("jander_screenshot", {}), ("jander_screenshot", {"format": "jpeg"})):
        server.tool(op, args)                           # warm up (opens the backend)
        t0 = time.perf_counter()
        for _ in range(20):
            server.tool(op, args)
        ms = (time.perf_counter() - t0) / 20 * 1000
        warnings.warn(f"TIMING {op} {args}: {ms:.1f} ms per call (fake 1920x1080 screen)")
        assert ms < 1000
