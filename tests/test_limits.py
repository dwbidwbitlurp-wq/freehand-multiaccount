"""Offline FH Menu rate-limit tests. The only provider is a temporary stand-in."""

import fcntl
import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

src = Path(__file__).resolve().parents[1] / "wsl"
loader = importlib.machinery.SourceFileLoader("fh_limits", str(src / "fh-slots-json"))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(mod)


def test_states():
    user = {"email": "one@example.com", "planType": "plus"}
    acct = {"result": {"account": user}}
    limit = {"result": {"rateLimits": {"primary": {"windowDurationMins": 300, "usedPercent": 100}}}}
    ok = mod.summarize_limits(acct, limit)
    assert ok["state"] == "ok" and ok["windows"][0]["remaining_percent"] == 0
    for code, expected in [
        (401, "signed_out"),
        (403, "denied"),
        (429, "throttled"),
        ("account_suspended", "suspended"),
        ("account_deactivated", "deactivated"),
        ("subscription_expired", "subscription_expired"),
        ("account_banned", "banned"),
    ]:
        err = {"error": {"data": {"code": code}}}
        assert mod.summarize_limits(err, {})["state"] == expected
        assert mod.summarize_limits(acct, err)["state"] == expected
    assert mod.error_state({"message": "Failed to authenticate due to network timeout"}) == "error"
    assert mod.error_state({"message": "access denied"}) == "denied"
    assert mod.summarize_limits({"result": {"account": None}}, {})["state"] == "signed_out"
    assert mod.summarize_limits(acct, {})["state"] == "error"
    changed = mod.updated_cache(dict(ok, plan="free"), ok, 100)
    assert changed["state"] == "ok" and changed["previous_plan"] == "plus"
    assert mod.updated_cache(dict(ok, plan="free"), changed, 180)["changed_at"] == 100
    assert "previous_plan" not in mod.updated_cache(dict(ok, plan="free"), changed, 86501)
    assert "previous_plan" not in mod.updated_cache(
        dict(ok, codex_email="two@example.com", plan="free"), ok, 100
    )
    assert not mod.auto_due({"state": "throttled", "checked": 100}, 160)
    assert mod.auto_due({"state": "throttled", "checked": 100}, 400)
    print(
        "PASS: no false ban/expiry from 0%, 403, missing quota or downgrade; service notices and retry pauses"
    )


def test_timing():
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp)
        bin_dir = h / ".local/bin"
        bin_dir.mkdir(parents=True)
        for name in ("fh-slots-json", "fh-refresh-limits"):
            shutil.copyfile(src / name, bin_dir / name)
            (bin_dir / name).chmod(0o700)
        stub = bin_dir / "codex"
        stub.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
for line in sys.stdin:
    req=json.loads(line)
    if 'id' not in req:continue
    resp={}
    if req['method']=='account/read':
        with (Path.home()/'requests').open('a') as log:
            print(int(req['params']['refreshToken']),file=log)
        resp={'account':{'planType':'plus','email':'one@example.com'}}
    elif req['method']=='account/rateLimits/read':
        resp={'rateLimits':{'primary':{'windowDurationMins':300,'usedPercent':26},'secondary':{'windowDurationMins':10080,'usedPercent':96}}}
    print(json.dumps({'id':req['id'],'result':resp}),flush=True)
""")
        stub.chmod(0o700)
        env = dict(HOME=tmp, PATH="/usr/bin:/bin", LANG="C.UTF-8")

        def batch(arg="", code=0):
            args = [bin_dir / "fh-refresh-limits", "--menu", "--count", "3"]
            if arg:
                args.append(arg)
            result = subprocess.run(args, capture_output=True, timeout=6, env=env, text=True)
            assert result.returncode == code, result.returncode
            return json.loads(result.stdout) if result.stdout else None

        assert batch("--opening") == []
        folder = h / ".freehand-1"
        (folder / "codex").mkdir(parents=True)
        (folder / "codex/auth.json").write_text("{}")
        assert batch("--opening")[0]["limits"]["windows"][0]["remaining_percent"] == 74
        cache = folder / "limits-cache.json"
        assert cache.stat().st_mode & 0o777 == 0o600
        assert batch("--opening")[0]["limits"]["state"] == "ok"
        assert batch("--auto")[0]["limits"]["state"] == "ok"
        assert (h / "requests").read_text().splitlines() == ["0", "0"]
        row = json.loads(cache.read_bytes())
        # Simulate a slow slot: its successful response is only 53.2 seconds old
        # at the next 60s tick. Do not skip the tick or misreport data freshness.
        assert 0 < row['batch_started'] <= row['checked']
        row['batch_started'] = time.time() - 60
        row['checked'] = row['batch_started'] + 6.8
        assert mod.auto_due(row, row['batch_started'] + 60)
        assert not mod.auto_due(row, row['batch_started'] + 30)
        assert not mod.auto_due(dict(row, state='throttled'), row['batch_started'] + 300)
        assert not mod.auto_due(dict(row, state='error', failures=2), row['batch_started'] + 120)
        cache.write_text(json.dumps(row))
        assert batch("--auto")[0]["limits"]["state"] == "ok"
        assert batch()[0]["limits"]["state"] == "ok"
        with (h / ".config/freehand-multi/refresh.lock").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            client = subprocess.Popen(
                [bin_dir / "fh-refresh-limits", "--menu", "--opening", "--count", "3"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
            )
            time.sleep(0.5)
            assert client.poll() is None
        output, _ = client.communicate(timeout=6)
        assert client.returncode == 0 and json.loads(output)[0]["limits"]["state"] == "ok"
        assert (h / "requests").read_text().splitlines() == ["0", "0", "0", "1"]
        print(
            "PASS: refresh on each open, 60s tick, manual refresh, no overlap, no requests for unlinked slots"
        )


def test_transient():
    email = "one@example.com"
    row = dict(state="ok", plan="plus", codex_email=email, windows=[{"remaining_percent": 73}])
    failure = dict(state="error", detail="timeout")
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "codex").mkdir()
        (d / "codex/auth.json").write_text("{}")
        with patch.object(mod, "CODEX_BIN", "/bin/true"), patch.object(mod, "query_codex") as rpc:
            rpc.side_effect = [failure, row, failure, failure, {"state": "denied"}]
            recovered = mod.fetch_codex_limits(d, fresh=True)
            assert rpc.call_count == 2 and recovered["state"] == "ok" and recovered["attempts"] == 2
            cached = mod.fetch_codex_limits(d, fresh=True)
            assert rpc.call_count == 4 and cached["state"] == "error" and cached["stale"]
            assert cached["last_ok"] == recovered["checked"] and cached["windows"] == row["windows"]
            denied = mod.fetch_codex_limits(d, fresh=True)
            assert rpc.call_count == 5 and "windows" not in denied
    old = dict(row, checked=1)
    assert "windows" not in mod.updated_cache(failure, old, 4000)
    assert "windows" not in mod.updated_cache(dict(failure, codex_email="two@example.com"), old, 30)
    assert (
        mod.summarize_limits({}, {"error": {"message": "HTTP 503"}})["detail"] == "service unavailable"
    )
    print("PASS: bounded retry, fallback, cross-account isolation and immediate stop on access errors")


def test_duplicate_link():
    # Local stand-in only: the test never starts a browser or a real account login.
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        tools = home / '.local/bin'
        tools.mkdir(parents=True)
        cli = tools / 'codex'
        cli.write_text('#!/bin/sh\necho link >> "$HOME/actions"\ntouch "$CODEX_HOME/auth.json"\n')
        cli.chmod(0o700)
        slot = home / '.freehand-1'
        slot.mkdir()

        def link():
            return subprocess.run(['sh', src / 'fh-slot', '1', 'limits'], env={'HOME': td, 'PATH': '/usr/bin:/bin'},
                                  capture_output=True, timeout=5).returncode

        with (slot / '.limits-link.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert link() == 75 and not (home / 'actions').exists()
        assert link() == 0
        assert link() == 73  # previously connected, no cached reading yet
        cache = slot / 'limits-cache.json'
        for state in ('ok', 'throttled', 'error', 'pending', 'denied', 'banned'):
            cache.write_text(json.dumps({'state': state, 'checked': time.time()}))
            assert link() == 73 and json.loads(cache.read_text())['state'] == state
        assert (home / 'actions').read_text().splitlines() == ['link']
        cache.write_text(json.dumps({'state': 'signed_out', 'checked': 1}))
        assert link() == 73  # sign-out from before the current login
        cache.write_text(json.dumps({'state': 'signed_out', 'checked': time.time()}))
        assert link() == 0 and not cache.exists()
        assert (home / 'actions').read_text().splitlines() == ['link', 'link']
        print('PASS: already linked and concurrent link attempts preserve existing data')


if __name__ == "__main__":
    test_duplicate_link()
    test_states()
    test_transient()
    test_timing()
