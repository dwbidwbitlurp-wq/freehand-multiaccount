"""No account or network. Exercise a real web agent, not the helper reporting code."""

import json
import os
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

wsl = Path(__file__).resolve().parents[1] / "wsl"
with (
    tempfile.TemporaryDirectory(prefix="fh-wire-") as tmp,
    patch("socket.socket.connect", side_effect=AssertionError("network")),
):
    h = Path(tmp)
    home = h / ".freehand-1"
    home.mkdir()
    work = h / "demo"
    work.mkdir()
    conf = h / ".config/freehand-multi"
    conf.mkdir(parents=True)
    (conf / "config.env").write_text("FH_SLOT_COUNT=2\n")
    os.environ.update(
        HOME=tmp,
        FREEHAND_HOME=str(home),
        XDG_CONFIG_HOME=str(h / ".config"),
        FH_SLOT="1",
        FH_CHAT_MODE="Shared",
    )
    cfg = dict(
        auth="chatgpt",
        model="gpt-6.3-astra",
        provider="openai-responses",
        api_base="https://api.openai.com/v1",
        reasoning_effort="high",
        session_titles="off",
        projects={str(work): "trusted"},
    )
    (home / "config.json").write_text(json.dumps(cfg))
    from freehand import server, session
    from freehand.control import ControlError
    from freehand.runtime import providers

    studio = runpy.run_path(str(wsl / "studio.py"))
    studio["install"]()
    runpy.run_path(str(wsl / "agents/freehand-web.py"))["enable"]()
    import transfer

    hub = server.Hub(work)
    c = hub.create(work)
    a = c.agent
    a.steerable = False
    assert "persistent" not in c.state()["efforts"]
    assert "persistent" in session.model_efforts(dict(cfg, auth="api_key"))
    try:
        c.configure("reasoning_effort", "persistent")
    except ControlError:
        pass
    else:
        raise AssertionError("unsupported clock enabled")
    choice = next((c.dir / ".state").glob("fh-choice-*.json"))
    choice.write_text(
        json.dumps(
            dict(model=cfg["model"], reasoning_effort="xhigh", persistent="persistent")
        )
    )
    state = c.state()
    assert state["reasoning_effort"] == "xhigh" and not state.get("fh_choice_problem")
    c.busy = True
    c.configure("reasoning_effort", "low")
    c.listeners.append(lambda event: None)
    handoff = transfer.start(c)
    assert handoff

    def send(agent, url, headers, body, read):
        assert (
            body["reasoning"]["effort"] == "xhigh"
            and "experimental" not in body["reasoning"]
        )
        assert all(t.get("type") != "clock" for t in body["tools"])
        state = c.state()
        wire = state["studio_wire"]
        assert (
            wire == dict(live=True, model=cfg["model"], sent="xhigh")
            and state["pending"]["reasoning_effort"] == "low"
        )
        assert json.loads(handoff.path.read_bytes())["wire"] == wire
        agent._on_stream(
            "response.created", dict(response={"reasoning": {"effort": "high"}})
        )
        assert c.state()["studio_wire"]["reported"] == "high"
        return {"status": "completed", "output": [], "usage": {}}

    try:
        with patch.object(providers, "_post", send):
            a._send_once("demo", "chatgpt")
        assert c.state()["studio_wire"]["live"] is False
        with patch.object(
            providers, "_post", side_effect=providers.HTTPStatusError(400, "test")
        ):
            try:
                a._send_once("demo", "chatgpt")
            except providers.HTTPStatusError:
                pass
            else:
                raise AssertionError("expected rejection")
        assert (
            c.state()["studio_wire"]["live"] is False
            and "reported" not in c.state()["studio_wire"]
        )
        assert (
            studio["effort_value"]({}) is None
            and studio["effort_value"]({"reasoning_effort": "xhigh"}) == "xhigh"
        )
        assert (
            studio["effort_value"](
                {"reasoning": {"experimental": {"persistent": {"deadline": "24h"}}}}
            )
            == "persistent"
        )
        events = [e for e in c.buffer if e.get("type") == "studio_wire"]
        assert len(events) >= 5 and "demo" not in str(events)
        c.busy = False
        assert not c.apply_pending()
        state = c.state()
        assert state["studio_wire"] is None and state["reasoning_effort"] == "low"
        print(
            "PASS: loaded old Persistent as xhigh, no clock or deadline; sent vs reported vs pending; shared receipt, idle and failure."
        )
    finally:
        handoff.finish()
        c.closed = True
