"""Synthetic profiles: no real logins or outbound requests, even on failure."""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

WSL = Path(__file__).resolve().parents[1] / "wsl"
sys.path.insert(0, str(WSL / "agents"))


def run(home):
    os.environ.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        FH_SLOT="1",
        FH_CHAT_MODE="Shared",
        FREEHAND_HOME=str(home / ".freehand-1"),
    )
    import auto_chat as ac
    from freehand.runtime.agent import Agent, ModelError
    from freehand.runtime.providers import HTTPStatusError, Responses

    root = home / ".freehand-shared/sessions"
    config = home / ".config/freehand-multi"
    config.mkdir(parents=True)
    (config / "config.env").write_text("FH_SLOT_COUNT=4\n")
    bin = home / ".local/bin"
    bin.mkdir(parents=True)
    shutil.copyfile(WSL / "fh-slots-json", bin / "fh-slots-json")
    codex = bin / "codex"
    codex.write_text("#!/bin/sh\nexit 2\n")
    codex.chmod(0o700)
    cfg = {
        "model": "my-test-model",
        "api_base": "https://api.openai.com/v1",
        "auth": "chatgpt",
        "provider": "openai-responses",
        "workdir": str(home),
        "reasoning_effort": "xhigh",
    }
    for i in range(1, 5):
        d = ac.slot_home(i)
        d.mkdir()
        ac.atomic(
            d / "auth.json",
            {
                "active": "test",
                "accounts": {
                    "test": {
                        "subject": str(i),
                        "refresh_token": "dummy",
                        "access_token": f"demo_{i}",
                        "expires_at": time.time() + 90000,
                    }
                },
            },
        )

    def cache(n, left=97, state="ok", age=0, week=97):
        d = ac.slot_home(n)
        (d / "codex").mkdir(exist_ok=True)
        (d / "codex/auth.json").touch()
        ac.atomic(
            d / "limits-cache.json",
            dict(
                checked=time.time() - age,
                state=state,
                windows=[
                    dict(remaining_percent=week, minutes=10080),
                    dict(remaining_percent=left, minutes=300),
                ]
                if left is not None
                else [],
            ),
        )

    def make(i):
        chat = root / f"20261224-123456-{i:06x}"
        (chat / ".state").mkdir(parents=True)
        ac.atomic(chat / "session.json", {"id": chat.name})
        ac.atomic(chat / "config.json", cfg)
        (chat / "prompt.md").write_text("test")
        return chat

    cache(1)
    cache(2, 89)
    a, b = make(1), make(2)

    def setup(chat=a, order=(1, 3, 2, 4), mode="auto"):
        return ac.options(
            chat,
            cfg,
            {
                "mode": mode,
                "action": "save",
                "version": ac.load(chat).get("version"),
                "order": [
                    dict(n=n, key=ac.profile(n)["key"], unknown=n in (3, 4))
                    for n in order
                ],
            },
        )

    opened = []
    ac.preopen = lambda c, n: opened.append((c.name, n))

    # In the dialog only reserves are checked. Slot 1 stays primary even if
    # the reserve has better limits or local usage data is unavailable.
    def checked(n):
        return dict(n=n, key=ac.profile(n)["key"], unknown=False)

    def form(c):
        saved = ac.load(c)
        return dict(
            action="save",
            mode="auto",
            version=saved.get("version"),
            expected_current=saved.get("current"),
            primary=checked(1),
            order=[checked(2)],
        )

    cache(1, 8)
    settings = form(a)
    result = ac.options(a, cfg, settings)
    assert result["current"] == 1 and result["warm"] == 2 and opened == [(a.name, 2)]
    assert ac.options(a, cfg, form(a))["current"] == 1 and len(opened) == 1
    old = form(a)
    cache(1, 5)
    assert ac.step(a)["current"] == 2
    for payload in (old, dict(form(a), primary=checked(1), expected_current=2)):
        try:
            ac.options(a, cfg, payload)
        except ValueError:
            pass
        else:
            raise AssertionError("stale or reordered primary accepted")
    assert ac.load(a)["current"] == 2
    setup(a, (), "off")
    opened.clear()
    print(
        "PASS: primary separate from reserve at 8%, no duplicate preopen, stale dialog rejected"
    )
    # Different entry and continuation thresholds. Windows deliberately reversed.
    cache(1, 100, week=14)
    cache(2, 95, week=3.9)
    opts = ac.options(a, cfg, {"action": "get"})["rows"]
    assert (
        opts[0]["five_hour"] == 100
        and opts[0]["week"] == 14
        and not opts[0]["reserve_low"]
    )
    assert opts[1]["reserve_low"]
    assert setup(a, (2, 1, 3))["current"] == 1
    cache(1, 98, week=3)
    assert setup(a, (1, 2, 3))["current"] == 1
    cache(1, 98, week=2.1)
    assert ac.step(a)["warm"] is None
    cache(1, 98, week=2)
    assert ac.step(a)["warm"] == 3
    cache(1, 98, week=1.1)
    assert ac.step(a)["current"] == 1
    cache(1, 98, week=1)
    assert ac.step(a)["current"] == 3
    cache(1, 97, week=2)
    assert setup(a, (1, 3))["current"] == 3  # Not eligible for re-entry.
    setup(a, (), "off")  # Return to the original browser, then enable Auto there.
    cache(2, 90, week=4)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(2, 90, week=3.9)
    cache(1, 97, week=1)
    assert ac.step(a)["current"] == 3
    setup(a, (), "off")
    cache(1, 86, week=2)
    cache(2, 90, week=5)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, None, "error")
    assert ac.step(a)["current"] == 2
    setup(a, (), "off")
    cache(1, 86, week=2)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, 86, week=None)
    assert ac.step(a)["current"] == 2
    cache(1, 10, week=7)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, 5, week=7)
    assert ac.step(a)["current"] == 2
    print(
        "PASS 5h 100 / weekly 14, weekly eligibility 4 vs 3.9, preload 2, switch 1, signal loss and late reserve drop"
    )
    cache(1)
    cache(2, 89)
    opened.clear()
    assert setup()["current"] == 1 and ac.load(b) == {}
    assert not ac.supported(dict(cfg, api_base="http://127.0.0.1:8123"))
    cache(1, 10.1)
    assert ac.step(a)["warm"] is None
    cache(1, 10)
    assert ac.step(a)["warm"] == 3
    cache(1, 5.1)
    assert ac.step(a)["current"] == 1
    cache(1, 5)
    assert ac.step(a)["current"] == 3
    assert opened == [(a.name, 3)]
    cache(1, 10)
    setup()
    cache(1, None, "error")
    assert ac.step(a)["current"] == 3
    cache(1, 9)
    setup()
    cache(1, 9, age=25)
    assert ac.step(a)["current"] == 3
    cache(1, 90)
    setup()
    cache(1, None, "error")
    assert ac.step(a)["current"] == 1
    cache(1, 8, age=90)
    assert setup()["current"] == 1 and ac.load(a)["warm"] is None
    cache(1, 8)
    assert ac.step(a)["warm"] == 3
    cache(1, None, "error")
    assert ac.step(a)["current"] == 3
    cache(1, 77)
    setup()
    setup(b)
    opened.clear()
    cache(1, 10)
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(ac.step, [a, b] * 10))
    assert sorted(opened) == [(a.name, 3), (b.name, 3)]
    cache(1, 3)
    assert ac.step(a)["current"] == 3 and ac.step(b)["current"] == 3
    print(
        "PASS 10 preloads once, 5.1 stays, 5 switches, low + error/stale, parallel independent chats share a slot"
    )
    cache(1, 80)
    cache(2, 60)

    def fake_agent(chat, i):
        d = make(i)
        ag = Agent(d)
        ag.log_to_stderr = False
        ag.start()
        ac.attach(ag, chat)
        ag.items = [
            {"type": "message", "role": "user", "content": "hello"},
            {"type": "reasoning", "encrypted_content": "bound-to-A"},
            {
                "type": "function_call",
                "call_id": "tool1",
                "name": "bash",
                "arguments": "{}",
            },
            {
                "type": "function_call_output",
                "call_id": "tool1",
                "output": "finished once",
            },
        ]
        return ag

    setup(a, (3, 4, 2))
    opened.clear()
    agents = [fake_agent(a, i) for i in range(3, 8)]
    traces = {ag: [] for ag in agents}
    barrier = threading.Barrier(len(agents))

    def invoke(ag, token, kind):
        assert kind == "chatgpt"
        body = Responses().body(ag, True)
        assert body["model"] == cfg["model"] and body["reasoning"] == {
            "effort": "xhigh"
        }
        assert (
            body["input"][-1]["output"] == "finished once" and len(body["input"]) == 3
        )
        traces[ag].append(token)
        if token == "demo_3":
            barrier.wait(timeout=5)
            raise HTTPStatusError(
                429, '{"error":{"code":"subscription_sharing_usage_limit_exceeded"}}'
            )
        return {"model": "server-snapshot", "output": []}

    for ag in agents:
        ag._send_request = lambda token, kind, a=ag: invoke(a, token, kind)
    with ThreadPoolExecutor(5) as pool:
        replies = list(pool.map(lambda a: a.call_model(), agents))
    assert all(r["model"] == "server-snapshot" for r in replies)
    assert opened == [(a.name, 4)] and all(
        t == ["demo_3", "demo_4"] for t in traces.values()
    )
    assert ac.load(a)["current"] == 4 and ac.load(b)["current"] == 3
    assert "demo_" not in ac.path(a).read_text()
    import helper_choice

    with patch.object(
        ac.auth, "list_models", return_value=[{"slug": "gpt-test"}]
    ) as catalog:
        assert helper_choice.catalog(cfg, a, source=True) == (["gpt-test"], 4)
        catalog.assert_called_once_with("demo_4")
    print(
        "PASS model catalog follows the selected API profile, not the browser profile"
    )
    print(
        "PASS five simultaneous Freehand calls: unknown -> explicit usage quota -> same next account; same tool pairs and model"
    )
    ag = agents[0]
    for code, http, partial in [
        ("access_denied", 403, False),
        ("other", 429, False),
        ("usage_limit_reached", 429, True),
    ]:
        called = []

        def reject(token, kind):
            called.append(token)
            if partial:
                ag._on_stream("response.output_text.delta", {"delta": "partial"})
            raise HTTPStatusError(http, json.dumps({"error": {"code": code}}))

        ag._send_request = reject
        try:
            ag.call_model()
        except ModelError:
            pass
        else:
            raise AssertionError("must not treat as success")
        assert called == ["demo_4"] and ac.load(a)["current"] == 4
    # An active request continues, but the next call (including the worker) uses the new profile.
    in_flight = threading.Event()
    release = threading.Event()
    calls = []

    def waiting(token, kind):
        calls.append(token)
        in_flight.set()
        assert release.wait(5)
        return {"model": "unchanged"}

    ag._send_request = waiting
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(ag.call_model)
        assert in_flight.wait(3)
        setup(a, (1,), "pin")
        release.set()
        assert future.result()["model"] == "unchanged"
    ag.call_model()
    assert calls == ["demo_4", "demo_1"]
    print(
        "PASS live switch keeps in-flight response; 403, generic 429 and partial output are never replayed"
    )
    setup(a, (3, 4))
    calls.clear()

    def spent(token, kind):
        calls.append(token)
        raise HTTPStatusError(429, '{"error":{"code":"usage_limit_reached"}}')

    ag._send_request = spent
    for _ in range(2):
        try:
            ag.call_model()
        except ModelError:
            pass
        else:
            raise AssertionError("retry after exhaustion")
    assert calls == ["demo_3", "demo_4"] and not ac.load(a)["current"]
    setup(a, (3, 4))
    ac.atomic(ac.slot_home(3) / "auth.json", {})
    try:
        ag.call_model()
    except ModelError:
        pass
    else:
        raise AssertionError("replaced account")
    assert len(calls) == 2
    print("PASS exhausted queue stops, no cycling or use of replaced identities")
    cache(1, 80, age=40)
    info = ac.profile(1)
    saw = []
    with patch.dict(ac.limits(), fetch_codex_limits=lambda *a, **kw: saw.append(kw)):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: ac.refresh(1, info["key"]), range(16)))
        assert len(saw) == 1 and saw[0]["automatic"]
        fixed = saw[0]["batch_started"]
        with patch.object(time, "time", return_value=fixed + 9.9):
            ac.refresh(1, info["key"])
        assert len(saw) == 1
        with patch.object(time, "time", return_value=fixed + 10):
            ac.refresh(1, info["key"])
        assert len(saw) == 2
        cache(1, None, "throttled")
        with patch.object(time, "time", return_value=fixed + 20):
            ac.refresh(1, info["key"])
        assert len(saw) == 2
    print(
        "PASS per-slot coalescing over 16 concurrent checks, 10s cadence and service backoff"
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory(prefix="fh-autoroute-") as tmp,
        patch("socket.socket.connect", side_effect=AssertionError("network")),
    ):
        run(Path(tmp))
