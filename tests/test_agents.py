"""Integration checks against a temporary HOME and a local stand-in model. No real account calls."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
WSL = HERE.parent / "wsl"

if __name__ == "__main__" and len(sys.argv) == 1:
    with tempfile.TemporaryDirectory(prefix="fh-agents-test-") as tmp:
        h = Path(tmp)
        bin = h / ".local/bin"
        bin.mkdir(parents=True)
        pkg = h / ".local/share/fh-agents"
        exe = (Path.home() / ".local/bin/freehand").resolve(strict=True)
        (bin / "freehand").symlink_to(exe)
        py = exe.with_name("python")
        env = dict(
            PATH=str(bin) + ":/usr/bin:/bin",
            HOME=tmp,
            USER="demo",
            LANG="C.UTF-8",
            PYTHONUTF8="1",
            SHELL="/bin/bash",
            FH_SKIP_BINARIES="1",
            FH_SLOT_COUNT="3",
        )

        def install(mode="Keep"):
            subprocess.run(
                ["sh", WSL / "install-wsl.sh"],
                env={**env, "FH_CHAT_MODE": mode},
                cwd=h,
                check=True,
                stdout=subprocess.PIPE,
                timeout=20,
            )

        install()
        assert (pkg / ".fh-menu-mode").read_text().strip() == "Shared"
        install()
        assert (pkg / ".fh-menu-mode").read_text().strip() == "Shared"
        print("PASS fresh install and upgrade default to Shared", flush=True)
        subprocess.run(
            [py, "-B", "-u", __file__, "test"],
            env={**env, "FH_CHAT_MODE": "Shared"},
            cwd=HERE,
            timeout=85,
            check=True,
        )
        install("Agents")
        install()
        assert (pkg / ".fh-menu-mode").read_text().strip() == "Agents"
        subprocess.run(
            [py, "-B", HERE / "test_private.py"],
            env={**env, "FH_CHAT_MODE": "Agents"},
            cwd=HERE,
            check=True,
            timeout=15,
        )
        assert (pkg / "fast_history.py").is_file()
        assert (pkg / "seen_sync.py").is_file()
        install("Isolated")
        assert not (pkg / "fast_history.py").exists()
        assert not (pkg / "seen_sync.py").exists()
        install()
        assert (
            not (bin / "fh-agent").is_symlink()
            and not (h / ".freehand-1/skills/agent/SKILL.md").is_symlink()
        )
        assert any((h / ".freehand-shared/sessions").glob("*/session.json"))
        assert (pkg / ".fh-menu-mode").read_text().strip() == "Isolated"
        (pkg / ".fh-menu-mode").unlink()
        install()
        assert (pkg / ".fh-menu-mode").read_text().strip() == "Agents"
        print("PASS disabling preserves chat files; legacy upgrade preserves private histories")
        sys.exit(0)

assert sys.argv[1:] == ["test"] and Path.home().name.startswith("fh-agents-test-")
h = Path.home()
bin = h / ".local/bin"
pkg = h / ".local/share/fh-agents"
work = h / "test project"
work.mkdir()
conf = h / ".config/freehand-multi"
conf.mkdir(parents=True, exist_ok=True)
(conf / "config.env").write_text("FH_SLOT_COUNT=3\n")
slot = lambda n: h / f".freehand-{n}"
seen = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["content-length"])))
        seen.append(req)
        messages = req["messages"]
        latest = next(
            (
                m
                for m in reversed(messages)
                if m["role"] in ("user", "tool") and not str(m.get("content")).startswith("[harness]")
            ),
            messages[-1],
        )
        text = str(latest.get("content"))
        if latest["role"] == "user" and "ERROR_PROBE" in text:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"intentional test error"}}')
            return
        answer = "mock:" + req["model"]
        call = None
        if latest["role"] == "user" and ("TOOL_PROBE" in text or "SLEEP_PROBE" in text):
            command = (
                "sleep 25"
                if "SLEEP_PROBE" in text
                else 'echo "ACTIVE=$FH_SLOT"; basename "$FREEHAND_SESSION"; fh-agent list || true'
            )
            call = {
                "id": "test1",
                "type": "function",
                "function": {
                    "name": "bash",
                    "arguments": json.dumps(
                        {"command": command, "timeout_s": 35, "description": "test"}
                    ),
                },
            }
        elif latest["role"] == "tool":
            answer = text
        elif "FIRST_PROBE" in text:
            answer = "INITIAL_REPLY"
        elif "FOLLOW_PROBE" in text:
            answer = "history:" + str("INITIAL_REPLY" in str(messages))
        elif "PARALLEL" in text:
            time.sleep(0.6)
        msg = {"role": "assistant", "content": answer}
        if call:
            msg.update(tool_calls=[call], content=None)
        body = json.dumps(
            {
                "model": req["model"],
                "choices": [
                    {"message": msg, "index": 0, "finish_reason": "tool_calls" if call else "stop"}
                ],
                "usage": {"prompt_tokens": 14, "completion_tokens": 6},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


mock = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=mock.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d/v1" % mock.server_port
for n in (1, 2):
    slot(n).mkdir(exist_ok=True)
    (slot(n) / "config.json").write_text(
        json.dumps(
            {
                "model": f"mock{n}",
                "provider": "openai-chat",
                "auth": "none",
                "api_base": base,
                "session_titles": "off",
                "reasoning_effort": "high",
                "projects": {str(work): "trusted"},
            }
        )
    )


def run(*args, ok=True, env=None, stdin=None):
    p = subprocess.run(args, cwd=work, input=stdin, capture_output=True, env=env, text=True, timeout=20)
    if (p.returncode == 0) != ok:
        for log in h.glob(".freehand-*/sessions/*/agents/*/runner.log"):
            if log.stat().st_size:
                print(log.read_text()[-1500:])
        raise AssertionError((args, p.returncode, p.stdout[-900:], p.stderr[-900:]))
    return p.stdout


def current(n):
    os.environ.update(FH_SLOT=str(n), FREEHAND_HOME=str(slot(n)), CODEX_HOME=str(slot(n) / "codex"))
    os.environ.pop("FREEHAND_SESSION", None)


current(1)
from freehand import cli, control, server, session, usercommands
from freehand.runtime.agent import Agent

before = session.context_block(work)
run(bin / "fh-slot", "12", "cli", "skills")
assert (slot(12) / "skills/agent/SKILL.md").is_file()
assert before == session.context_block(work), "normal context changed"
assert "agent" in [x["name"] for x in server.Hub(work).commands(work, None)]
assert "SKILL.md" in usercommands.expand(work, "/agent test")
assert "agent" in run(bin / "fh-slot", "3", "cli", "skills")
assert (slot(3) / "skills/agent/SKILL.md").is_file()
print("PASS install twice, slot added later, /agent, byte-identical normal context")
for n in (1, 2):
    data = run(bin / f"fh{n}-cli", "-p", "HELLO", "--json")
    assert f"mock{n}" in data, data[:150]
print("PASS original fh1-cli, fh2-cli and per-slot routing")
current(1)
hub = server.Hub(work)
d = session.create(work, interactive=True, web=True)
os.environ["FREEHAND_SESSION"] = str(d)
agent = Agent(d)
agent.log_to_stderr = False
agent.start()
assert agent.submit(before + "FIRST_PROBE")[1] == "INITIAL_REPLY"
source = (d / "transcript.json").read_bytes()
assert cli.pick_session(work, None, True) == d
originals = {s["id"] for s in session.all_sessions()}
cmd = bin / "fh-agent"
with agent._session_lock():
    print(run(cmd, "run", "check", "-", stdin="TOOL_PROBE"))
    reply = run(cmd, "result", "check")
    assert "ACTIVE=1" in reply and "вложенный запуск" in reply and "check" in reply, reply
    assert "INITIAL_REPLY" not in (d / "agents/check/transcript.json").read_text()
    run(cmd, "start", "one", "PARALLEL")
    run(cmd, "start", "two", "PARALLEL")
    assert run(cmd, "list").count("[running]") == 2
    assert run(cmd, "wait", "one", "two").count("[done]") == 2
    assert "INITIAL_REPLY" in run(cmd, "run", "again", "FIRST_PROBE")
    assert "history:True" in run(cmd, "ask", "again", "FOLLOW_PROBE")
    run(cmd, "start", "slow", "SLEEP_PROBE")
    time.sleep(1)
    assert "stopped" in run(cmd, "stop", "slow")
    run(cmd, "start", "../wrong", "X", ok=False)
    run(cmd, "list", env={**os.environ, "FH_SLOT": "2"}, ok=False)
    assert source == (d / "transcript.json").read_bytes()
assert originals == {s["id"] for s in session.all_sessions()}
assert session.for_cwd(work, interactive_only=False)[0]["path"] == d
assert cli.pick_session(work, None, True) == d
print("PASS task via stdin, nested tools, parallel, ask, cancel, isolation, -c and -c -p")
agent.items.append(
    {"role": "assistant", "content": "portable", "reasoning_content": "INTERNAL_TEST_FIELD"}
)
agent.save_transcript()
agent.save_meta()
source = (d / "transcript.json").read_bytes()
# Test in-memory UI and endpoint via the normal server handler dispatch.
module = runpy.run_path(str(pkg / "freehand-web.py"))
module["enable"]()
from agents_panel import agents
from shared import HINT, ROOT, View, migrate, settings

assert len(session.all_sessions()) == 1
s = ROOT / d.name
c = hub.controller(d.name)
assert c.agent.cfg["model"] == "mock1"
assert c.agent.prompt.count(HINT) == 1 and len(c.agent.tools) == 1
assert not (s / "config.json").exists()
assert (View(s) / "config.json") == settings(1, s.name)
assert len(agents(s.name)["agents"]) == 5
assert (d / "transcript.json").read_bytes() == source
assert migrate() == []
# Timestamp changes in the legacy window must not spawn another chat.
for name in ["session.json", "messages.json", "transcript.json", "log/journal.jsonl"]:
    if (d / name).exists():
        os.utime(d / name, None)
assert migrate() == [] and len(session.all_sessions()) == 1
assert (d / "transcript.json").read_bytes() == source
print("PASS legacy re-import skipped after file timestamp changes")
print("PASS migrated old interactive chat, original unchanged, one prompt hint; no headless chats")
current(2)
hub2 = server.Hub(work)
c2 = hub2.controller(d.name)
assert c2.agent.cfg["model"] == "mock2", c2.agent.cfg["model"]
assert "INTERNAL_TEST_FIELD" not in str(c2.agent.items) and "INITIAL_REPLY" in str(c2.agent.items)
assert c2.send("FOLLOW_PROBE") == "started"
c2.worker.join(10)
assert not c2.busy
assert control.history(s)[-1]["text"] == "history:True", control.history(s)[-1]
assert seen[-1]["model"] == "mock2" and "INTERNAL_TEST_FIELD" not in str(seen[-1])
print("PASS model and provider isolation, share on continuation")
os.environ["FREEHAND_SESSION"] = str(s)
assert "ACTIVE=2" in run(cmd, "run", "newhelper", "TOOL_PROBE")
assert seen[-1]["model"] == "mock2"
job = next(a for a in agents(s.name)["agents"] if a["name"] == "newhelper")
print(job)
assert job["calls"] == 2 and job["model"] == "mock2" and job["tools"] == 1 and job["wire"]
assert "ACTIVE=2" in agents(s.name, "result", "newhelper", 2)["reply"]
run(cmd, "start", "watch", "SLEEP_PROBE")
time.sleep(1)
job = next(a for a in agents(s.name)["agents"] if a["name"] == "watch")
assert job["status"] == "running" and "test" in job["events"], job
agents(s.name, "stop", "watch", 2)
run(cmd, "wait", "watch", ok=False)
assert next(a for a in agents(s.name)["agents"] if a["name"] == "watch")["status"] == "stopped"
print("PASS running activity, stop from panel, result, subagent settings")
current(1)
os.environ["FREEHAND_SESSION"] = str(s)
assert not next(a for a in agents(s.name)["agents"] if a["name"] == "newhelper")["local"]
assert "newhelper" not in run(cmd, "list")
try:
    agents(s.name, "stop", "newhelper", 2)
except ValueError:
    pass
else:
    raise AssertionError("cross stop")
assert c.send("PARALLEL") == "started"
try:
    c2.send("BLOCK")
except control.ControlError:
    pass
else:
    raise AssertionError("concurrent writer not blocked")
c.worker.join(10)
assert not c.busy
assert seen[-1]["model"] == "mock1" and "history:True" in str(seen[-1])
assert (d / "transcript.json").read_bytes() == source
assert len(hub2.projects(work)[0]["sessions"]) == 1
print("PASS two-way context, no double writer, no duplicate sidebar, read-only remote helper")
new = hub.create(work)
assert new.dir.parent == ROOT and new.agent.cfg["model"] == "mock1"
assert new.send("FIRST_PROBE") == "started"
new.worker.join(10)
assert "INITIAL_REPLY" in str(control.history(new.dir))
assert len(hub2.projects(work)[0]["sessions"]) == 2
assert "FIRST_PROBE" in run(bin / "fh2-cli", "sessions")
print("PASS all new chats shared automatically; real CLI reads shared list")
# Independent processes, no shared interpreter or monkeypatched network.
peer = subprocess.Popen(
    [sys.executable, HERE / "test_peer.py", new.dir.name],
    cwd=work,
    env={**os.environ, "FH_SLOT": "2", "FREEHAND_HOME": str(slot(2))},
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)


def ask_peer(cmd, word):
    if cmd:
        print(cmd, file=peer.stdin, flush=True)
    assert peer.stdout.readline().strip() == word, word


try:
    ask_peer(None, "ready")
    assert new.send("PARALLEL") == "started"
    ask_peer("block", "blocked")
    new.worker.join(8)
    assert new.send("LIVE_PEER") == "started"
    new.worker.join(8)
    ask_peer("read", "live")
    ask_peer("answer", "answered")
    for _ in range(55):
        if "PEER_ANSWER" in str(new.agent.items) and not new.elsewhere:
            break
        time.sleep(0.1)
    assert "PEER_ANSWER" in str(new.agent.items)
    assert new.send("FOLLOW_PROBE") == "started"
    new.worker.join(8)
    assert "PEER_ANSWER" in str(seen[-1]) and "LIVE_PEER" in str(seen[-1])
    assert "mock1" == seen[-1]["model"]

    def recover(ch, payload):
        request = type("Request", (), {"hub": hub})()
        return server.Handler.post(request, ["api", "sessions", ch.dir.name, "fh-recover"], payload)

    def stale(ch, payload):
        try:
            recover(ch, payload)
        except server.ApiError:
            pass
        else:
            raise AssertionError("Unexpected double submit")

    assert new.send("ERROR_PROBE") == "started"
    new.worker.join(8)
    action = new.state()["fh_action"]
    assert action and action["kind"] == "resume", action
    assert recover(new, action)["result"] == "started"
    stale(new, action)
    new.worker.join(8)
    assert not new.state().get("fh_action")
    stale(new, action)
    assert "ERROR_PROBE" in str(seen[-1]) and "Продолжи последнюю" in str(seen[-1])
    assert new.send("SLEEP_PROBE") == "started"
    for _ in range(100):
        if new._turn_tools and new.agent.meta.get("status") == "running":
            break
        time.sleep(0.06)
    new.interrupt()
    new.worker.join(8)
    assert not new.busy and not new.state().get("fh_action")
    print("PASS error recovery only on failures; no replay after success/stop or double-click")
    ask_peer("start-other", "alive")
    for _ in range(70):
        transfer = new.state().get("fh_action")
        if transfer:
            break
        time.sleep(0.05)
    assert transfer and transfer["kind"] == "transfer" and transfer["source"] == 2, transfer
    stale(new, dict(transfer, revision="stale-request"))
    assert recover(new, transfer)["result"] == "started"
    ask_peer("check-stopped", "stopped")
    new.worker.join(8)
    assert not new.busy and not new.state().get("fh_action")
    assert seen[-1]["model"] == "mock1" and "Продолжи последнюю" in str(seen[-1]["messages"][-2:])
    assert "SLEEP_PROBE" in str(seen[-1])
    stale(new, transfer)
    print(
        "PASS live two-process takeover: interrupted tool, verified release, continued with other model, stale request rejected"
    )
finally:
    peer.stdin.close()
    peer.wait(timeout=8)
print(
    "PASS independent WSL processes: live native external history updates and writer lock both directions"
)
# Preserve local profile settings across a change in parent effort; test an explicit override too.
os.environ["FREEHAND_SESSION"] = str(new.dir)
new.configure("reasoning_effort", "low")
run(cmd, "run", "inherits", "FIRST_PROBE")
loaded = lambda agent: json.loads(
    (slot(1) / "fh-workers" / new.dir.name / "agents" / agent / "config.json").read_text()
)
assert loaded("inherits")["reasoning_effort"] == "low" and loaded("inherits")["model"] == "mock1"
run(cmd, "run", "override", "FIRST_PROBE", "--effort", "high")
assert loaded("override")["reasoning_effort"] == "high" and new.agent.cfg["reasoning_effort"] == "low"
assert json.loads(settings(2, new.dir.name).read_text())["reasoning_effort"] == "high"
assert not (Path(new.dir) / "config.json").exists()
print("PASS changed effort, per-agent override, independent local config")
web = subprocess.Popen(
    [bin / "fh-slot", "1", "web", "--json"],
    cwd=work,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)
try:
    line = web.stdout.readline()
    assert "url" in line and web.poll() is None, (line, web.poll())
finally:
    web.terminate()
    _, err = web.communicate(timeout=6)
    assert not err, err
print("PASS real web launcher")
