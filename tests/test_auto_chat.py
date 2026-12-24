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

    def setup(chat=a, order=(1, 3, 4), mode="auto", priority="manual"):
        return ac.options(
            chat,
            cfg,
            {
                "mode": mode,
                "priority": priority,
                "action": "save",
                "version": ac.load(chat).get("version"),
                "order": [
                    dict(n=n, key=ac.profile(n)["key"], unknown=n in (3, 4))
                    for n in order
                ],
            },
        )

    opened = []

    def no_window(*args, **kwargs):
        opened.append(True)
        raise AssertionError("Auto must not spawn a browser, a slot server or a shell")

    import types

    ac.subprocess = types.SimpleNamespace(
        Popen=no_window, DEVNULL=-3, SubprocessError=ac.subprocess.SubprocessError
    )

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
    assert result["current"] == 1 and result["warm"] == 2 and not opened
    assert ac.options(a, cfg, form(a))["current"] == 1 and not opened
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
        "PASS: primary separate from reserve at 8%, no browser launch, stale dialog rejected"
    )
    ac.atomic(
        ac.path(a), dict(mode="pin", current=2, version="old", order=[checked(2)])
    )
    assert ac.load(a) == {"mode": "off", "version": "old"}
    try:
        setup(a, (1,), "pin")
    except ValueError:
        pass
    else:
        raise AssertionError("legacy override accepted")
    setup(a, (), "off")
    print("PASS: stale pins ignored and old UI requests rejected")
    # Auto priorities are not a stale snapshot of the UI or selection order.
    now = time.time()

    def meter(n, h, w, short, week):
        x = ac.profile(n).copy()
        x.update(
            left=min(h, w),
            five_hour=h,
            week=w,
            resets={"five_hour": now + short, "week": now + week},
        )
        return x

    x = meter(1, 100, 1, 30, 500)
    y = meter(2, 0, 45, 800, 40000)
    assert ac.eligible_after(x, now) == now + 500 < ac.eligible_after(y, now)
    assert ac.eligible_after(meter(1, 4, 1, 400, 700), now) == now + 700
    assert ac.eligible_after(meter(1, 100, 4, 200, 600), now) == 0
    cache(1, 8)
    cache(2, 83)
    cache(3, 100, week=1)
    cache(4, 100, week=28)
    assert setup(a, (1, 3, 2, 4), priority="auto")["warm"] == 4
    cache(4, 100, week=1)
    cache(1, 5)
    assert ac.step(a)["current"] == 2
    for n in (3, 4):
        (ac.slot_home(n) / "limits-cache.json").unlink()
        (ac.slot_home(n) / "codex/auth.json").unlink()
    setup(a, (), "off")
    opened.clear()
    print(
        "PASS 1% week skipped; 100% first; first usable reset across different windows"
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
    assert not opened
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
    assert not opened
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

    setup(a, (3, 4))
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
        original = body["input"]
        if token == "demo_4":
            assert ac.RESUME_NOTE in str(original[-1])
            original = original[:-1]
        assert original[-1]["output"] == "finished once" and len(original) == 3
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
    assert not opened and all(t == ["demo_3", "demo_4"] for t in traces.values())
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
    setup(a, (4, 2))
    for code, http, partial in [
        ("access_denied", 403, False),
        ("other", 429, False),
        ("usage_limit_reached", 429, True),
    ]:
        called = []

        def reject(token, kind):
            called.append(token)
            if partial:
                ag._on_stream(
                    "response.output_item.added", {"item": {"type": "function_call"}}
                )
                ag._on_stream(
                    "response.function_call_arguments.delta", {"delta": "unfinished"}
                )
            raise HTTPStatusError(http, json.dumps({"error": {"code": code}}))

        ag._send_request = reject
        try:
            ag.call_model()
        except ModelError:
            pass
        else:
            raise AssertionError("must not treat as success")
        assert called == ["demo_4"]
        if partial:
            assert ac.load(a)["current"] == 2 and 4 in ac.load(a)["spent"]
            setup(a, (4, 2))
        else:
            assert ac.load(a)["current"] == 4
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
        setup(a, (1, 2))
        release.set()
        assert future.result()["model"] == "unchanged"
    ag.call_model()
    assert calls == ["demo_4", "demo_1"]
    print(
        "PASS live switch keeps in-flight response; 403, generic 429 and ambiguous tool events are never replayed"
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
    # Public text cut off by a quota boundary becomes an assistant fragment.
    # It survives reload; the one-off instruction is not a permanent user turn.
    interrupted = make(26)
    setup(interrupted, (1, 2))
    worker = fake_agent(interrupted, 27)
    worker.items[0]["content"] = [
        {"type": "input_text", "text": "job"},
        {"type": "input_image", "image_url": "data:image/png;base64,QQ=="},
    ]
    worker.save_transcript()
    worker.save_meta()
    parts = []

    def restart_text(token, kind):
        parts.append(token)
        if token == "demo_1":
            worker._on_stream("response.created", {})
            worker._on_stream(
                "response.output_item.added",
                {"item": {"type": "message", "role": "assistant"}},
            )
            worker._on_stream("response.output_text.delta", {"delta": "Часть "})
            worker._on_stream("response.output_text.delta", {"delta": "ответа"})
            raise HTTPStatusError(429, '{"error":{"code":"usage_limit_reached"}}')
        body = Responses().body(worker, True)["input"]
        assert (
            body[-2]["role"] == "assistant"
            and body[-2]["content"][0]["text"] == "Часть ответа"
        )
        assert "input_image" in str(body) and ac.RESUME_NOTE in str(body[-1])
        assert (
            body[-3]["output"] == "finished once"
            and str(body).count("finished once") == 1
        )
        return {"model": "server", "output": []}

    worker._send_request = restart_text
    assert worker.call_model()["model"] == "server" and parts == ["demo_1", "demo_2"]
    copy = worker.state_dir / "fh-handoff.json"
    content = copy.read_bytes()
    assert "Часть ответа" in content.decode() and ac.RESUME_NOTE not in content.decode()
    assert (copy.stat().st_mode & 0o077) == 0
    failed = Agent(worker.h)
    failed.log_to_stderr = False
    assert failed.start()
    assert failed.items == json.loads(content)["items"]
    assert sum("Часть ответа" in str(x) for x in failed.items) == 1
    with patch("os.replace", side_effect=OSError("full")):
        try:
            ac.checkpoint(worker)
        except ModelError:
            pass
        else:
            raise AssertionError("missing error on disk full")
    assert copy.read_bytes() == content and not list(copy.parent.glob(".fh-handoff-*"))
    print(
        "PASS: assistant fragment, attachment and completed tools restored exactly once; failed write preserves checkpoint"
    )
    # Synthetic time, independent agents and a mocked meter: no real tokens,
    # browser, waits for service resets, or model probes.
    from freehand.runtime.agent import Cancelled

    def loop(chat, minutes=5, order=(1, 2)):
        return ac.options(
            chat,
            cfg,
            dict(
                action="save",
                mode="auto",
                interval=minutes,
                priority="manual",
                version=ac.load(chat).get("version"),
                order=[dict(checked(n), unknown=n in (3, 4)) for n in order],
            ),
        )

    # Use real Agent.call_model with fake transport. Only the test clock advances.
    from freehand.runtime.agent import Cancelled

    def pause_case(i, status, delays, interval=5):
        c = make(i)
        loop(c, interval, (3, 4))
        a = fake_agent(c, i + 1)
        a.cfg["stream_max_retries"] = 0
        a.save_transcript()
        moment = [time.time()]
        start = moment[0]
        sent = []
        pauses = []

        def dispatch(token, kind):
            assert token == "demo_3" and a.items[-1]["output"] == "finished once"
            assert not any(ac.RESUME_NOTE in str(item) for item in a.items)
            sent.append(round(moment[0] - start))
            if len(sent) <= len(delays):
                raise HTTPStatusError(
                    status,
                    '{"error":{"message":"temporary failure"}}',
                    delays[len(sent) - 1],
                )
            return {"model": "test"}

        def fast_forward(seconds):
            assert a._fh_waiting and seconds <= 1
            st = ac.load(c)
            pause = st["service_pause"]
            assert pause["status"] == status and pause["slot"] == 3 and not st["spent"]
            assert ac.inspect_state(st)["service_pause"] == pause
            assert ac.step(c)["current"] == 3
            assert (a.state_dir / "fh-handoff.json").exists()
            if moment[0] < pause["until"] - 0.1:
                pauses.append(round(pause["until"] - moment[0]))
                moment[0] = pause["until"] - 0.05
            else:
                moment[0] = pause["until"]

        a._send_request = dispatch
        a._sleep = fast_forward
        with (
            patch.object(time, "time", lambda: moment[0]),
            patch.object(ac, "checkpoint", wraps=ac.checkpoint) as check,
        ):
            assert a.call_model()["model"] == "test"
            assert check.call_count == 1
        assert (
            not a._fh_waiting
            and "service_pause" not in ac.load(c)
            and a._send_request is dispatch
        )
        return pauses, sent

    assert pause_case(180, 403, [None, 0], 10) == ([300, 300], [0, 300, 600])
    assert pause_case(182, 403, [720]) == ([720], [0, 720])
    assert pause_case(184, 429, [None], 10) == ([600], [0, 600])
    assert pause_case(186, 429, [900]) == ([900], [0, 900])
    assert pause_case(188, 503, [765]) == ([765], [0, 765])
    assert pause_case(190, 500, [None]) == ([300], [0, 300])
    print(
        "PASS same identity, repeat temporary 403 at 300 and 600 s, 429/500/503 backoff, Retry-After, one checkpoint"
    )

    for i, denial in enumerate(
        (
            "access_denied",
            "account_deactivated",
            "content_policy_violation",
            "partial",
            "tool",
            "stop",
            "off",
        )
    ):
        c = make(200 + i * 2)
        loop(c, 5, (3, 4))
        runner = fake_agent(c, 201 + i * 2)
        seen_tokens = []

        def refused(token, kind):
            seen_tokens.append(token)
            if denial == "partial":
                runner._on_stream(
                    "response.output_text.delta", {"delta": "partial reply"}
                )
            if denial == "tool":
                runner._on_stream(
                    "response.function_call_arguments.delta", {"delta": "unfinished"}
                )
            raise HTTPStatusError(403, json.dumps({"error": {"code": denial}}))

        def interrupt(t):
            assert denial in ("stop", "off") and runner._fh_waiting
            if denial == "stop":
                runner.cancel()
            else:
                setup(c, (), mode="off")

        runner._send_request = refused
        runner._sleep = interrupt
        try:
            runner.call_model()
        except Cancelled:
            assert denial == "stop"
        except ModelError:
            assert denial != "stop"
        else:
            raise AssertionError("unsafe replay")
        assert seen_tokens == ["demo_3"] and not getattr(runner, "_fh_waiting", False)
        if denial != "stop":
            assert "service_pause" not in ac.load(c)
    print(
        "PASS no retry on hard denial, partial text or tool, Stop/Auto-off cancel service wait"
    )

    # No extra wake-ups on either side of the deadline: one real request
    # can enter the transport, while all peers wait behind the trial lock.
    concurrent = make(240)
    loop(concurrent, 10, (3, 4))
    start = time.time()
    clock = [start]
    assert ac._pause_service(
        concurrent, ac.load(concurrent), ModelError(403, "temporary"), 0
    )
    clock[0] = ac.load(concurrent)["service_pause"]["until"] - 1
    peers = [fake_agent(concurrent, n) for n in (241, 242, 243)]
    ready = threading.Barrier(4, timeout=5)
    probing, release = threading.Event(), threading.Event()
    calls_seen = []

    def peer_wait(peer, t):
        if not hasattr(peer, "saw_wait"):
            peer.saw_wait = True
            ready.wait()
        time.sleep(0.01)

    def after_pause(token, kind):
        assert token == "demo_3"
        calls_seen.append(token)
        probing.set()
        assert release.wait(5)
        return {"model": "test"}

    for peer in peers:
        peer._sleep = lambda t, peer=peer: peer_wait(peer, t)
        peer._send_request = after_pause
    with patch.object(time, "time", lambda: clock[0]), ThreadPoolExecutor(3) as pool:
        workers = [pool.submit(peer.call_model) for peer in peers]
        try:
            ready.wait()
            assert not calls_seen
            clock[0] += 1
            assert probing.wait(4)
            time.sleep(0.12)
            assert calls_seen == ["demo_3"]
            release.set()
            assert all(job.result(timeout=4)["model"] == "test" for job in workers)
            assert len(calls_seen) == 3 and "service_pause" not in ac.load(concurrent)
        finally:
            release.set()
            for peer in peers:
                peer.cancel()
    print(
        "PASS three agents sleeping, one shared recovery request, every pending job completed once"
    )

    # Both meters refresh between scans. The five-hour reset must not win
    # merely because it was listed before the earlier weekly reset.
    soon = make(32)
    cache(1, 0, week=50)
    cache(2, 83, week=1)
    now = time.time()
    for number, index, delay in [(1, 1, 190), (2, 0, 55)]:
        file = ac.slot_home(number) / "limits-cache.json"
        record = json.loads(file.read_bytes())
        record["windows"][index]["resets_at"] = now + delay
        ac.atomic(file, record)
    ac.options(
        soon,
        cfg,
        dict(action="save", mode="auto", interval=5, order=[checked(1), checked(2)]),
    )
    frozen = ac.load(soon)
    assert frozen["reset_priority"] == {"1": now + 190, "2": now + 55}
    with (
        patch.object(time, "time", return_value=frozen["next_check"] + 1),
        patch.object(
            ac, "refresh", lambda n, key: cache(n, 100 if n == 1 else 83, week=60)
        ),
    ):
        ac._scan(soon, frozen)
        assert ac.load(soon)["current"] == 2
    print(
        "PASS: earliest blocking weekly reset beats later 5h reset when both renew between scans"
    )
    # #1 is available already. #2 at 1% weekly stays selected, then recovers
    # without waiting for #1 to run out or restarting the active call.
    extra = make(33)
    cache(1, 0)
    cache(2, 100, week=1)
    state = loop(extra, 5)

    def renew_first(n, key):
        cache(n, 80 if n == 1 else 100, week=60 if n == 1 else 1)

    with (
        patch.object(time, "time", return_value=state["next_check"] + 1),
        patch.object(ac, "refresh", renew_first),
    ):
        ac._scan(extra, ac.load(extra))
        mid = ac.load(extra)
        assert (
            mid["current"] == 1
            and mid["spent"] == [2]
            and ac.next_reserve(mid, 1) is None
        )
        assert all(
            r["selected"]
            for r in ac.options(extra, cfg, {"action": "get"})["rows"]
            if r["n"] in (1, 2)
        )
    with (
        patch.object(time, "time", return_value=mid["reserve_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 100, week=28)),
    ):
        ac._refresh_reserves(extra, mid)
        resumed = ac.load(extra)
        assert (
            resumed["current"] == 1
            and resumed["spent"] == []
            and ac.next_reserve(resumed, 1) == 2
        )
    print(
        "PASS: 1% weekly reserve remains selected and re-enters after verified reset during an active cycle"
    )
    z = make(21)
    cache(1, 0)
    cache(2, 0)
    result = loop(z, 10)
    waiting = ac.load(z)
    assert (
        ac.waiting(result) and waiting["next_check"] == waiting["waiting_since"] + 600
    )
    assert not ac.waiting(ac.load(a))
    # A worker cannot wake the queue early or use a stale response.
    seen = []
    with patch.object(ac, "refresh", lambda n, key: seen.append(n)):
        ac._scan(z, waiting)
        assert not seen
        with patch.object(time, "time", return_value=waiting["next_check"] + 1):
            ac._scan(z, waiting)
            assert seen == [1, 2] and ac.waiting(ac.load(z))
    try:
        loop(z, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("unsafe interval")
    # Exhaustion and recovery keep the same call alive. Both workers share
    # one scan, a bad first meter cannot suppress the second.
    cache(1, 0)
    cache(2, 0)
    loop(z, 5)
    st = ac.load(z)
    assert st["next_check"] == st["waiting_since"] + 300
    opened.clear()
    seen.clear()
    sent = []
    agents2 = [fake_agent(z, j) for j in (22, 23)]
    reached = threading.Event()

    def restored(n, key):
        seen.append(n)
        if n == 1:
            raise OSError("synthetic unavailable meter")
        cache(n, 91)

    def answered(agent, token, kind):
        sent.append(token)
        assert token == "demo_2" and ac.RESUME_NOTE in str(agent.items[-1])
        assert agent.items[-2]["output"] == "finished once"
        return {"model": "server-snapshot", "output": []}

    for w in agents2:
        w._send_request = lambda token, kind, a=w: answered(a, token, kind)
        w._sleep = lambda t: (reached.set(), time.sleep(0.03))
    with patch.object(ac, "refresh", restored), ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(w.call_model) for w in agents2]
        try:
            if not reached.wait(3):
                for future in pending:
                    if future.done():
                        future.result()
                raise AssertionError("workers did not reach waiting phase")
            assert not seen and not sent
            with ac.edit(z) as dest:
                dest["next_check"] = time.time() - 0.1
            for future in pending:
                assert future.result(timeout=3)["model"] == "server-snapshot"
        finally:
            for w in agents2:
                w.cancel()
    assert seen == [1, 2] and sent == ["demo_2", "demo_2"] and not opened
    assert all(ac.RESUME_NOTE not in str(w.items) for w in agents2)
    print(
        "PASS 5/10 minute waiting, one scan for two live callers, broken first meter, no probes, one-shot note"
    )
    # Preserve the initial order after a complete cycle, skip unavailable and
    # never let a slow scan revive a disabled queue.
    cache(1, 0)
    cache(2, 0)
    loop(z, 5, (2, 1))
    st = ac.load(z)
    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80)),
    ):
        ac._scan(z, st)
        assert ac.load(z)["current"] == 2
    cache(1, 0)
    cache(2, 0)
    loop(z)
    st = ac.load(z)

    def disable(n, key):
        setup(z, (), "off")
        cache(n, 90)

    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", disable),
    ):
        ac._scan(z, st)
        assert ac.load(z)["mode"] == "off"
    cache(1, 0)
    cache(2, 0)
    loop(z)
    w = fake_agent(z, 24)
    with ThreadPoolExecutor(1) as pool:
        f = pool.submit(w.call_model)
        time.sleep(0.1)
        w.cancel()
        try:
            f.result(timeout=2)
        except Cancelled:
            pass
        else:
            raise AssertionError("not cancelled")
    # Unknown balance: official server reset time is honored, no probing.
    loop(z, 5, (3, 4))
    cutoff = time.time() + 540
    assert (
        ac.step(z, failed=3, version=ac.load(z)["version"], deadline=cutoff)["current"]
        == 4
    )
    st = ac.step(z, failed=4, version=ac.load(z)["version"], deadline=cutoff + 900)
    with patch.object(time, "time", return_value=st["next_check"] + 1):
        ac._scan(z, st)
        assert ac.waiting(ac.load(z))
    st = ac.load(z)
    with patch.object(time, "time", return_value=st["next_check"] + 1):
        ac._scan(z, st)
        assert ac.load(z)["current"] == 3
    print(
        "PASS original priority, stop, disabling during scan and official unmetered reset time"
    )
    # Simulate several 5 minute rounds in one live turn, including slot 10
    # without a Codex meter or a provider reset date. Never probe a model.
    (config / "config.env").write_text("FH_SLOT_COUNT=10\n")
    ac.slot_home(10).mkdir()
    ac.atomic(
        ac.slot_home(10) / "auth.json",
        {
            "active": "test",
            "accounts": {
                "test": {
                    "subject": "10",
                    "refresh_token": "dummy",
                    "access_token": "demo_10",
                    "expires_at": time.time() + 90000,
                }
            },
        },
    )
    wake = make(51)
    opts = [dict(checked(n), unknown=True) for n in (3, 10)]
    ac.options(
        wake,
        cfg,
        dict(mode="auto", action="save", order=opts, priority="manual", interval=5),
    )
    first = ac.load(wake)
    ac.step(wake, failed=3, version=first["version"])
    sleepy = ac.step(wake, failed=10, version=first["version"])
    assert ac.waiting(sleepy)
    shown = ac.options(wake, cfg, dict(action="get"))
    assert shown["primary"] == 3 and shown["retryable"] == [3, 10]
    # Opening this chat from another profile and editing priority must not add
    # that window to the queue or immediately retry the exhausted account.
    original_due = sleepy["next_check"]
    ac.options(
        wake,
        cfg,
        dict(
            action="save",
            mode="auto",
            interval=5,
            priority="manual",
            version=sleepy["version"],
            primary=opts[0],
            expected_current=None,
            order=opts[1:],
        ),
    )
    sleepy = ac.load(wake)
    assert ac.waiting(sleepy) and sleepy["next_check"] == original_due
    assert [r["n"] for r in sleepy["order"]] == [3, 10]
    calls2, reads = [], []
    agents3 = [fake_agent(wake, j) for j in (52, 53, 54)]
    for agent in agents3:
        agent.save_transcript()
        agent.load_transcript_if_edited = lambda **kw: reads.append(True)
        agent._sleep = lambda t: time.sleep(0.01)

    def retry_unknown(token, kind):
        g = ac.load(wake)["generation"]
        calls2.append((g, token))
        if token == "demo_10" and g == 3:
            return {"model": "test", "output": []}
        if token == "demo_3" and g == 2:
            raise HTTPStatusError(503, '{"error":{"code":"unavailable"}}')
        raise HTTPStatusError(429, '{"error":{"code":"usage_limit_reached"}}')

    for agent in agents3:
        agent._send_request = retry_unknown
    clock = [time.time()]

    def scan_with_clock(c, snap):
        if clock[0] >= snap["next_check"]:
            ac._scan(c, snap)

    with (
        patch.object(time, "time", lambda: clock[0]),
        patch.object(ac, "schedule_scan", scan_with_clock),
        ThreadPoolExecutor(3) as pool,
    ):
        jobs = [pool.submit(agent.call_model) for agent in agents3]
        try:
            for i in range(3):
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    snap = ac.load(wake)
                    if ac.waiting(snap) and snap.get("generation", 0) == i:
                        break
                    for job in jobs:
                        if job.done():
                            job.result()
                    time.sleep(0.01)
                assert ac.waiting(snap) and (
                    not i or snap["next_check"] == clock[0] + 300
                )
                clock[0] = snap["next_check"] - 0.01
                time.sleep(0.04)
                assert ac.waiting(ac.load(wake)) and len(calls2) == i * 2
                clock[0] += 0.02
            for job in jobs:
                assert job.result(timeout=5)["model"] == "test"
        finally:
            for agent in agents3:
                agent.cancel()
    assert not reads and not opened
    assert calls2 == [
        (1, "demo_3"),
        (1, "demo_10"),
        (2, "demo_3"),
        (2, "demo_10"),
        (3, "demo_3"),
        (3, "demo_10"),
        (3, "demo_10"),
        (3, "demo_10"),
    ], calls2
    assert ac.load(wake)["current"] == 10 and not ac.load(wake)["trial"]
    assert not ac.load(wake)["skipped"]
    assert (
        ac.step(wake, failed=10, version=ac.load(wake)["version"], generation=1)[
            "current"
        ]
        == 10
    )
    print(
        "PASS repeated meterless cycles: three workers, slot 10 recovers, no early probes/reloaded contexts"
    )

    # An error in the meter must not unselect a previously chosen account.
    cache(1, None, "denied")
    cache(2, 0)
    temp = make(55)
    loop(temp, 5, (1, 2))
    snap = ac.load(temp)
    assert ac.waiting(snap)
    row = ac.options(temp, cfg, dict(action="get"))["rows"][0]
    assert row["available"] and row["selected"] and row["blocked"]
    with (
        patch.object(time, "time", return_value=snap["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80)),
    ):
        ac._scan(temp, snap)
        assert ac.load(temp)["current"] == 1 and not ac.load(temp)["skipped"]
    print(
        "PASS temporary meter error remains checked; later success clears stale status"
    )
    cache(2, 90)
    loop(temp, 5, (3, 4, 2))
    assert ac.next_reserve(ac.load(temp), 3) == 4
    print("PASS manual unknown before metered reserve")
    # A newly signed-in account in slot 10 cannot receive the waiting chat.
    snap = ac.load(wake)
    ac.step(wake, failed=10, version=snap["version"])
    snap = ac.load(wake)
    assert ac.waiting(snap)
    login = ac.slot_home(10) / "auth.json"
    data = json.loads(login.read_bytes())
    data["accounts"]["test"]["subject"] = "different"
    ac.atomic(login, data)
    with patch.object(
        time, "time", return_value=max(clock[0] + 302, snap["next_check"] + 1)
    ):
        ac._scan(wake, snap)
        assert 10 in ac.load(wake)["spent"] and ac.load(wake)["current"] == 3
    print("PASS replacement account excluded after wait")
    (config / "config.env").write_text("FH_SLOT_COUNT=4\n")
    # Reading an open picker must never fetch usage or visit a transcript.
    import tracemalloc
    import gc

    reads = []
    raw_read = Path.read_bytes

    def tracked(path):
        if path.name in ("transcript.json", "journal.jsonl", "fh-handoff.json"):
            reads.append(path.name)
        return raw_read(path)

    with (
        patch.object(ac, "refresh", side_effect=AssertionError("meter poll from UI")),
        patch.object(Path, "read_bytes", tracked),
        patch.dict(
            ac.limits(), fetch_codex_limits=lambda *a, **kw: reads.append("model")
        ),
    ):

        def batch():
            for _ in range(60):
                ac.options(z, cfg, {"action": "get"})
            gc.collect()
            return tracemalloc.get_traced_memory()[0]

        tracemalloc.start()
        first_mem = batch()
        last_mem = batch()
        tracemalloc.stop()
        assert not reads and last_mem - first_mem < 256 * 1024
    print(
        "PASS 120 cache-only UI reads; retained Python bytes in second batch:",
        last_mem - first_mem,
    )
    with patch.object(
        threading.Thread, "start", side_effect=RuntimeError("no resources")
    ):
        ac._pending.add(z)
        ac._launch(z, "unused", lambda: None)
        assert z not in ac._pending
    print("PASS startup failure releases scanner guard")
    # The manual check is atomic across windows and cannot shorten an
    # explicit provider deadline. Without a meter it only wakes the live task.
    nowchat = make(76)
    loop(nowchat, 5, (3, 4))
    version = ac.load(nowchat)["version"]
    ac.step(nowchat, failed=3, version=version, deadline=time.time() + 1800)
    ac.step(nowchat, failed=4, version=version)
    due = ac.load(nowchat)["next_check"]

    def click(i):
        try:
            ac.options(
                nowchat, cfg, dict(action="check_now", version=version, next_check=due)
            )
        except ValueError:
            return False
        return True

    with patch.object(ac, "schedule_scan") as jobs, ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(click, range(8))) == 1 and jobs.call_count == 1
    ac._scan(nowchat, ac.load(nowchat))
    assert ac.load(nowchat)["current"] == 4
    ac.step(nowchat, failed=4, version=version)
    due = ac.load(nowchat)["next_check"]
    assert not click(1)
    with (
        patch.object(time, "time", return_value=time.time() + 61),
        patch.object(ac, "schedule_scan") as jobs,
    ):
        assert click(1) and jobs.call_count == 1
    print(
        "PASS manual scan: 1/8 simultaneous clicks, cooldown, official deadline respected"
    )
    # Old high levels cannot override a newer explicit quota response.
    cache(1, 80)
    cache(2, 0)
    loop(z)
    st = ac.step(z, failed=1, version=ac.load(z)["version"])
    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80 if n == 1 else 0)),
    ):
        ac._scan(z, st)
        assert ac.waiting(ac.load(z))
    cache(1, 70)
    cache(2, 80)
    setup(z, (1, 2))
    w = fake_agent(z, 25)
    record = []

    def login_failed(token, kind):
        record.append(token)
        if token == "demo_1":
            raise ac.auth.NeedLogin("expired")
        return {"model": "test", "output": []}

    w._send_request = login_failed
    assert w.call_model()["model"] == "test" and record == ["demo_1", "demo_2"]
    assert ac.load(z)["skipped"] == [1]
    print(
        "PASS no rapid retries of rejected quotas; expired login skipped before any output"
    )
    setup(a, (3, 4))
    ac.atomic(ac.slot_home(3) / "auth.json", {})
    try:
        ag.call_model()
    except ModelError:
        pass
    else:
        raise AssertionError("replaced account")
    assert calls == ["demo_3", "demo_4", "demo_4"] and ac.load(a)["skipped"] == [3]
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
