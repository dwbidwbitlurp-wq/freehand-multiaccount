"""Check that Agents never discovers the shared or neighbouring profile's chats."""

import os
import runpy
from pathlib import Path

from freehand import server, session
from freehand.runtime.agent import Agent

home = Path.home()
assert home.name.startswith("fh-agents-test-")
os.environ.update(FH_SLOT="1", FREEHAND_HOME=str(home / ".freehand-1"))
runpy.run_path(str(home / ".local/share/fh-agents/freehand-web.py"))["enable"]()
from agents_panel import agents

assert session.sessions_dir() == home / ".freehand-1/sessions"
assert "Общие · #" not in server.STATIC["/app.js"][0].decode()
local = next(r for r in session.all_sessions() if r["interactive"])
agent = Agent(local["path"])
agent.start()
assert agent.prompt.count("Subagents are available via fh-agent --help.") == 1
assert all(a["slot"] == 1 for a in agents(local["id"])["agents"])
other = next(s.name for s in (home / ".freehand-shared/sessions").iterdir() if s.name != local["id"])
try:
    agents(other)
except ValueError:
    pass
else:
    raise AssertionError("Shared chat visible in Agents mode")
print("PASS Agents: local history, local reports, single hint")
