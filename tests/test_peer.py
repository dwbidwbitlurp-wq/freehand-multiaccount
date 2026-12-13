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
    if line.strip() == "answer":
        assert c.send("PEER_ANSWER") == "started"
        c.worker.join(8)
        assert not c.busy and c.agent.cfg["model"] == "mock2"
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
