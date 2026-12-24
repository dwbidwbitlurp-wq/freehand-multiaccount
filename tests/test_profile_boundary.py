"""Synthetic profiles: check that a request reports its own slot, never a browser cookie.
No network access or real credential stores. Test HTTP and WebSocket independently.
"""

import json
import os
import runpy
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

wsl = Path(__file__).resolve().parents[1] / "wsl"
with (
    tempfile.TemporaryDirectory(prefix="fh-test-origin-") as tmp,
    patch("socket.socket.connect", side_effect=AssertionError("network")),
):
    home = Path(tmp)
    work = home / "work"
    work.mkdir()
    os.environ.update(
        HOME=tmp,
        FREEHAND_HOME=str(home / ".freehand-4"),
        FH_SLOT="4",
        FH_CHAT_MODE="Shared",
        XDG_CONFIG_HOME=tmp + "/.config",
    )
    conf = home / ".config/freehand-multi"
    conf.mkdir(parents=True)
    (conf / "config.env").write_text("FH_SLOT_COUNT=4\n")
    cfg = dict(
        auth="chatgpt",
        model="gpt-6.3-astra",
        provider="openai-responses",
        api_base="https://api.openai.com/v1",
        reasoning_effort="high",
        session_titles="off",
        projects={str(work): "trusted"},
    )
    for i in [3, 4]:
        d = home / f".freehand-{i}"
        d.mkdir()
        (d / "config.json").write_text(json.dumps(cfg))
        (d / "auth.json").write_text(
            json.dumps(
                dict(
                    active="test",
                    accounts={
                        "test": dict(
                            subject=str(i),
                            refresh_token="dummy",
                            access_token=f"fake_{i}",
                            expires_at=time.time() + 3600,
                        )
                    },
                )
            )
        )
    from freehand import server
    from freehand.runtime import providers

    runpy.run_path(str(wsl / "studio.py"))["install"]()
    runpy.run_path(str(wsl / "agents/freehand-web.py"))["enable"]()
    import auto_chat as ac

    hub = server.Hub(work)
    c = hub.create(work)
    a = c.agent

    def profile(n):
        return (
            dict(
                n=n,
                key=ac.identity(n)[0],
                blocked=False,
                left=60,
                week=60,
                five_hour=60,
                signal=True,
                linked=True,
                status="ok",
            )
            if n in (3, 4)
            else None
        )

    ac.profile = profile
    ac.preopen = lambda *a: (_ for _ in ()).throw(AssertionError("no browser launch"))
    before = [(ac.slot_home(n) / "auth.json").read_bytes() for n in (3, 4)]
    calls = []
    events = []
    c.listeners.append(events.append)

    def checked(headers, body):
        assert headers["Authorization"] == f"Bearer fake_{n}" and "cookie" not in {
            k.lower() for k in headers
        }
        assert "fake_" not in json.dumps(body)
        state = c.state()
        assert state["studio_wire"]["api_slot"] == n and state["fh_auto"]["local"] == 4
        assert state["studio_wire"]["live"]
        calls.append(n)

    def post(agent, url, headers, body, read):
        checked(headers, body)
        return dict(status="completed", output=[], usage={})

    class MockSocket:
        def __init__(self, url, headers, **kwargs):
            self.headers = headers

        def send_json(self, body):
            checked(self.headers, body)

        def recv_json(self):
            return dict(
                type="response.completed",
                response=dict(status="completed", output=[], usage={}),
            )

        def close(self):
            pass

    c.busy = True
    try:
        with (
            patch.object(providers, "_post", post),
            patch.object(providers._wsclient(), "WebSocket", MockSocket),
        ):
            for steer in (False, True):
                a.steerable = steer
                for n in (4, 3, 4):
                    # Fixtures represent saved settings, not live routing actions.
                    ac.atomic(
                        ac.path(c.dir),
                        dict(
                            mode="auto",
                            spent=[],
                            warm=None,
                            current=n,
                            order=[dict(n=n, key=ac.identity(n)[0])],
                            version="test",
                        ),
                    )
                    a.call_model()
                    assert not c.state()["studio_wire"]["live"]
                    assert a._last_transport == ("websocket" if steer else "http")
        assert calls == [4, 3, 4] * 2 and "fake_" not in str(events)
        assert before == [(ac.slot_home(n) / "auth.json").read_bytes() for n in (3, 4)]
        print(
            "PASS: HTTP + WS headers and displayed slot match; no cookie, token in body or UI, or writes to either auth store."
        )
    finally:
        c.busy = False
        c.closed = True
