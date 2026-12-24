"""Temporary second process with the unmodified Freehand Controller.watch + event listener."""

import runpy
import sys
import time
from pathlib import Path

assert Path.home().name.startswith("fh-agents-test-")
runpy.run_path(str(Path.home() / ".local/share/fh-agents/freehand-web.py"))["enable"]()
from freehand import control, server

hub = server.Hub(Path.cwd())
c = hub.controller(sys.argv[1])
events = []
c.listeners.append(events.append)
print("ready", flush=True)
for line in sys.stdin:
    if line.strip() == "read":
        for _ in range(50):
            if any(
                ev.get("type") == "external"
                and not ev["state"]["elsewhere"]
                and any(x.get("text") == "LIVE_PEER" for x in ev["history"])
                for ev in events
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("No native live update")
        assert "LIVE_PEER" in str(c.agent.items)
        assert not c.elsewhere
        print("live", flush=True)
    if line.strip() == 'finish-naturally':
        import os, subprocess
        result = subprocess.run([Path.home()/'.local/bin/fh-agent','start','remains','LONG_BACKGROUND'],
                                env={**os.environ,'FREEHAND_SESSION':str(c.dir)}, capture_output=True, timeout=5)
        assert result.returncode==0, result.stderr
        assert c.send('END_NATURALLY')=='started'
        print('active',flush=True)
    if line.strip() == 'completed-naturally':
        c.worker.join(8)
        assert not c.busy and 'CONTINUITY_OK' in str(c.agent.items)
        print('success',flush=True)
    if line.strip() == "start-other":
        assert c.send("SLEEP_PROBE") == "started"
        for _ in range(100):
            if c.agent.meta.get("status") == "running" and c._turn_tools:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("no active command")
        print("alive", flush=True)
    if line.strip() == "check-stopped":
        c.worker.join(8)
        assert not c.busy
        assert any(ev.get("type") == "turn_end" and ev.get("status") == "interrupted" for ev in events)
        print("stopped", flush=True)
    if line.strip() == "answer":
        assert c.send("PEER_ANSWER") == "started"
        c.worker.join(8)
        assert not c.busy and c.agent.cfg["model"] == "mock1"
        print("answered", flush=True)
    if line.strip() == "block":
        try:
            c.send("must not start")
        except control.ControlError:
            print("blocked", flush=True)
        else:
            raise AssertionError("Double writer")
    if line.strip() == "stop":
        break
