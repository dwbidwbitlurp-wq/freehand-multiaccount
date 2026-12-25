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
    (conf / "config.env").write_text("FH_SLOT_COUNT=7\n")
    cfg = dict(
        auth="chatgpt",
        model="gpt-6.3-astra",
        provider="openai-responses",
        api_base="https://api.openai.com/v1",
        reasoning_effort="high",
        session_titles="off",
        projects={str(work): "trusted"},
    )
    for i in [2, 3, 4, 7]:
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
                            plan_usage=True,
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
            if n in (2, 3, 4, 7)
            else None
        )

    ac.profile = profile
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
        # Same shape as a ChatGPT plan quota rejection over a WebSocket.
        # No tool, no text, service status frames alone must not block handoff.

        profile_before = ac.profile

        def quota_profile(n):
            v = profile_before(n)
            if n == 7:
                v.update(
                    left=None,
                    week=None,
                    five_hour=None,
                    linked=False,
                    signal=False,
                    status="unlinked",
                )
            if n == 2:
                v.update(left=28, five_hour=100, week=28, signal=False)
            return v

        ac.profile = quota_profile
        ac.atomic(
            ac.path(c.dir),
            dict(
                mode="auto",
                current=7,
                order=[dict(n=i, key=ac.identity(i)[0], unknown=True) for i in [7, 2]],
                version="v",
                spent=[],
                warm=None,
            ),
        )
        trace = []
        quota_code = "usage_limit_reached"

        class QuotaSocket(MockSocket):
            def send_json(self, body):
                slot = int(self.headers["Authorization"].rsplit("_", 1)[1])
                assert not any(key.lower() == "cookie" for key in self.headers)
                assert "fake_" not in json.dumps(body)
                assert c.state()["studio_wire"]["api_slot"] == slot
                trace.append(slot)
                if slot == 7:
                    self.events = iter(
                        [
                            {
                                "type": "response.created",
                                "response": {"id": "synthetic"},
                            },
                            {"type": "response.in_progress"},
                            {
                                "type": "response.service_notice",
                                "sequence_number": 2,
                                "metadata": {"phase": "routing"},
                            },
                            {
                                "type": "error",
                                "sequence_number": 3,
                                "error": {
                                    "code": quota_code,
                                    "type": "invalid_request_error",
                                    "param": None,
                                    "message": "synthetic quota",
                                },
                            },
                        ]
                    )
                else:
                    assert slot == 2 and ac.RESUME_NOTE in str(body["input"])
                    self.events = iter(
                        [
                            {
                                "type": "response.created",
                                "response": {"id": "synthetic-next"},
                            },
                            {
                                "type": "response.output_text.delta",
                                "delta": "IN_PLACE_OK",
                            },
                            {
                                "type": "response.output_item.done",
                                "output_index": 0,
                                "item": {
                                    "type": "message",
                                    "role": "assistant",
                                    "content": [
                                        {"type": "output_text", "text": "IN_PLACE_OK"}
                                    ],
                                },
                            },
                            {
                                "type": "response.completed",
                                "response": {
                                    "status": "completed",
                                    "output": [
                                        {
                                            "type": "message",
                                            "role": "assistant",
                                            "content": [
                                                {
                                                    "type": "output_text",
                                                    "text": "IN_PLACE_OK",
                                                }
                                            ],
                                        }
                                    ],
                                    "usage": {},
                                },
                            },
                        ]
                    )

            def recv_json(self):
                return next(self.events)

        sid = c.dir.name
        events.clear()
        c.busy = False
        import subprocess

        original_popen = subprocess.Popen

        def no_browser(cmd, *args, **kwargs):
            if any(
                name in str(cmd).lower()
                for name in (
                    "fh-slot",
                    "fh-open-browser",
                    "chrome.exe",
                    "msedge.exe",
                    "brave.exe",
                )
            ):
                raise AssertionError("unexpected browser launch")
            return original_popen(cmd, *args, **kwargs)

        with (
            patch.object(providers._wsclient(), "WebSocket", QuotaSocket),
            patch("subprocess.Popen", side_effect=no_browser),
            patch(
                "webbrowser.open",
                side_effect=AssertionError("unexpected browser launch"),
            ) as launch,
        ):
            a.steerable = True
            assert c.send("TEST_CONTINUE") == "started"
            c.worker.join(12)
            assert not c.worker.is_alive()
            launch.assert_not_called()
            assert not c.busy
            assert hub.controller(sid) is c and c.agent is a
            assert "IN_PLACE_OK" in str(a.items), (
                trace,
                c.agent.meta.get("status"),
                [e["type"] for e in events][-15:],
            )
            assert "IN_PLACE_OK" in str(events)
            saved = json.loads((c.dir / "transcript.json").read_bytes())["items"]
            assert (
                str(saved).count("IN_PLACE_OK") == 1
                and str(saved).count("TEST_CONTINUE") == 1
            )
            assert ac.RESUME_NOTE not in str(saved)
        assert (
            trace == [7, 2]
            and ac.load(c.dir)["current"] == 2
            and ac.load(c.dir)["spent"] == [7]
        )
        print(
            "PASS: WebSocket quota exhaustion on #7 continued via #2, rendered and saved once in original #4 chat without opening Chrome."
        )

        # Subscription Sharing usage limit behaves as quota: rotate to the next
        # selected profile instead of waiting on the exhausted account.
        from freehand.runtime.agent import USAGE_LIMIT_CODE
        for mode_label, interval in (("cyclic", 5), ("single pass", 0)):
            c.closed = True
            c = hub.create(work)
            a = c.agent
            a.steerable = True
            events.clear()
            c.listeners.append(events.append)
            trace.clear()
            quota_code = USAGE_LIMIT_CODE
            cfg_state = dict(
                mode="auto",
                current=7,
                order=[dict(n=i, key=ac.identity(i)[0], unknown=True) for i in [7, 2]],
                version=f"plan-limit-{interval}",
                spent=[],
                warm=None,
            )
            if interval:
                cfg_state["interval"] = interval
            ac.atomic(ac.path(c.dir), cfg_state)
            with (
                patch.object(providers._wsclient(), "WebSocket", QuotaSocket),
                patch("subprocess.Popen", side_effect=no_browser),
                patch("webbrowser.open", side_effect=AssertionError("unexpected browser launch")) as launch,
            ):
                assert c.send("TEST_PLAN_ROTATE") == "started"
                c.worker.join(12)
                assert not c.worker.is_alive() and not c.busy
                launch.assert_not_called()
                assert trace == [7, 2], (mode_label, trace)
                st = ac.load(c.dir)
                assert not st.get("service_pause") and st["current"] == 2 and "7" in st.get("holds", {})
                assert "IN_PLACE_OK" in str(a.items)
            print(f"PASS: {mode_label} plan limit rotates #7 -> #2 without waiting or opening browser.")
    finally:
        c.busy = False
        c.closed = True
