"""Offline FH Menu rate-limit tests. The only provider is a temporary stand-in."""

import fcntl
import importlib.machinery
import importlib.util
import json
import math
import os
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


def test_strict_snapshot():
    account = {'result': {'account': {'type': 'chatgpt', 'email': 'one@example.com'}}}
    primary = {'windowDurationMins': 300, 'usedPercent': 0, 'resetsAt': 1900000000}
    good = {'result': {'rateLimits': {'limitId': 'codex', 'primary': primary}}}
    row = mod.summarize_limits(account, good)
    assert row['state'] == 'ok' and row['source'] == 'codex'
    assert row['windows'][0]['remaining_percent'] == 100
    assert mod.summarize_limits({}, good)['state'] == 'error'
    assert mod.summarize_limits({'result': {'account': {'type': 'apiKey'}}}, good)['state'] == 'error'
    for invalid in (False, True, -100, 101, float('inf'), float('nan'), '5', 10**1000):
        bad_primary = dict(primary, usedPercent=invalid)
        assert mod.summarize_limits(account, {'result': {'rateLimits': {
            'primary': bad_primary, 'secondary': primary}}})['state'] == 'error'
    for invalid in (True, math.nan, math.inf, -1):
        for key in ('windowDurationMins', 'resetsAt'):
            assert mod.parse_windows({'primary': dict(primary, **{key: invalid})}) == []
    assert mod.parse_windows({'primary': dict(primary, resetsAt=None, windowDurationMins=None)})[0]['minutes'] is None
    assert mod.summarize_limits(account, {'result': {'rateLimits': {
        'limitId': 'another-product', 'primary': primary}}})['state'] == 'error'
    assert mod.summarize_limits(account, {'result': {'rateLimitsByLimitId': {
        'codex': {'primary': dict(primary, usedPercent=77)}},
        'rateLimits': {'primary': primary}}})['windows'][0]['remaining_percent'] == 23
    print('PASS: strict finite percentages, optional windows, authentic Codex bucket and account result')


def test_identity_disabled_backoff():
    with tempfile.TemporaryDirectory() as td:
        slot = Path(td) / '.freehand-1'
        (slot / 'codex').mkdir(parents=True)
        auth = slot / 'codex/auth.json'
        auth.write_text('{}')
        freehand_auth = slot / 'auth.json'
        def fh(email, subject='subject1', token='fake'):
            freehand_auth.write_text(json.dumps({'active': 'one', 'accounts': {'one': {
                'email': email, 'subject': subject, 'issuer': 'example', 'refresh_token': token}}}))
        fh('One@Example.com')
        good = dict(state='ok', plan='plus', codex_email='one@example.com',
                    windows=[{'remaining_percent': 72, 'minutes': 300}])
        with patch.object(mod, 'CODEX_BIN', '/bin/true'), patch.object(mod, 'query_codex', return_value=good) as rpc:
            assert mod.fetch_codex_limits(slot, fresh=True)['state'] == 'ok'
            assert rpc.call_count == 1
            assert mod.read_cached_limits(slot)['windows'][0]['remaining_percent'] == 72
            fh('One@Example.com', token='fake-rotated')
            assert mod.read_cached_limits(slot)['state'] == 'ok', 'normal Freehand token refresh is not a re-link'
            marker = slot / '.fh-disabled'
            marker.symlink_to(slot / 'absent')
            assert mod.slot_disabled(slot)
            assert mod.read_cached_limits(slot)['stale']
            assert mod.fetch_codex_limits(slot, fresh=True)['stale']
            assert rpc.call_count == 1, 'disabled profile may retain display, never requests'
            marker.unlink()
            assert not mod.slot_disabled(slot)
            auth.write_text('{"dummy": 2}')
            assert mod.read_cached_limits(slot)['state'] == 'pending'
            assert mod.fetch_codex_limits(slot, fresh=True)['state'] == 'ok'
            fh('two@example.com', 'subject2')
            assert mod.read_cached_limits(slot)['state'] == 'pending'
            mismatch = mod.fetch_codex_limits(slot, fresh=True)
            assert mismatch['state'] == 'mismatch' and 'windows' not in mismatch
            assert mod.read_cached_limits(slot)['state'] == 'mismatch'
            fh('One@Example.com')
            rpc.return_value = dict(good, codex_email='')
            missing_email = mod.fetch_codex_limits(slot, fresh=True)
            assert missing_email['state'] == 'error' and 'windows' not in missing_email
            rpc.return_value = {'state': 'throttled'}
            assert mod.fetch_codex_limits(slot, fresh=True)['state'] == 'throttled'
            calls = rpc.call_count
            auth.write_text('{"dummy": 3}')
            assert mod.fetch_codex_limits(slot, fresh=True)['state'] == 'throttled'
            assert rpc.call_count == calls, 'auth rotation cannot prematurely clear provider cooldown'
        assert mod.slot_disabled(slot / 'auth.json')
        assert not mod.slot_disabled(slot / 'absent')
    print('PASS: stale cache cannot survive auth/identity changes, disable marker, mismatch and throttle')


def test_legacy_cache_identity():
    # Cache written by pre-provenance versions, not authenticated for this slot.
    with tempfile.TemporaryDirectory() as td:
        slot = Path(td)
        (slot / 'codex').mkdir()
        (slot / 'codex/auth.json').write_text('{}')
        fh = slot / 'auth.json'
        cache = slot / 'limits-cache.json'
        def set_email(email):
            fh.write_text(json.dumps({'active': 'one', 'accounts': {'one': {
                'subject': 'subject-unknown-email', 'email': email, 'refresh_token': 'fake'}}}))
        def legacy(state, email, remaining=91):
            cache.write_text(json.dumps(dict(state=state, checked=time.time(), last_ok=time.time() - 20,
                                            codex_email=email, windows=[dict(remaining_percent=remaining, minutes=300)])))
        with patch.object(mod, 'CODEX_BIN', '/bin/true'):
            for freehand_email, codex_email in [(None, 'someone-else@example.com'), ('one@example.com', None),
                                                 ('one@example.com', 'somebody-else@example.com')]:
                set_email(freehand_email)
                for state in ('ok', 'error'):
                    legacy(state, codex_email)
                    rejected = mod.read_cached_limits(slot)
                    assert rejected['state'] == 'pending' and 'windows' not in rejected
                    assert rejected['source'] == 'codex', 'keep legitimate local authorization; just reject cache'
            set_email(' One@Example.com ')
            legacy('ok', 'one@example.com', 0)
            assert mod.read_cached_limits(slot)['windows'][0]['remaining_percent'] == 0
            legacy('error', 'one@example.com')
            accepted = mod.read_cached_limits(slot)
            assert accepted['state'] == 'error' and accepted['stale'] and accepted['windows'][0]['remaining_percent'] == 91
        print('PASS: verified pairing required for fresh and stale legacy quota; legitimate zero and old format retained')


def test_rpc_identity_before_usage():
    # Stand-in reports a different or changing identity; no live account or API.
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        stub = d / 'codex'
        stub.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
d=Path(os.environ['CODEX_HOME'])
(d/'environment').write_text(json.dumps({'present': [name for name in ('OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL') if name in os.environ],
                                        'home': str(d), 'path': os.environ.get('PATH')}))
for line in sys.stdin:
    req=json.loads(line)
    if 'id' not in req: continue
    with (d/'calls').open('a') as out: print(req['method'], file=out)
    result={}
    if req['method']=='account/read':
        result={'account':{'type':'chatgpt','email':(d/'email').read_text()}}
        if req['id']==3 and (d/'change').exists(): result['account']['email']='changed@example.com'
    elif req['method']=='account/rateLimits/read':
        result={'rateLimits':{'limitId':'codex','primary':{'usedPercent':10}}}
    print(json.dumps({'id':req['id'],'result':result}),flush=True)
''')
        stub.chmod(0o700)
        (d / 'email').write_text('other@example.com')
        host_env = {'OPENAI_API_KEY': 'synthetic-host-key', 'CODEX_API_KEY': 'synthetic-codex-key',
                    'OPENAI_BASE_URL': 'https://invalid.test', 'CODEX_HOME': str(d / 'wrong-home')}
        with patch.object(mod, 'CODEX_BIN', str(stub)), patch.dict(os.environ, host_env):
            mismatch = mod.query_codex(d, refresh_token=False, expected_email='one@example.com')
            assert mismatch['state'] == 'mismatch' and 'windows' not in mismatch
            assert 'account/rateLimits/read' not in (d / 'calls').read_text()
            assert json.loads((d / 'environment').read_text()) == {
                'present': [], 'home': str(d), 'path': os.environ['PATH']}
            assert all(os.environ[name] == value for name, value in host_env.items()), 'only child env changed'
            (d / 'email').write_text('one@example.com')
            good = mod.query_codex(d, refresh_token=False, expected_email='one@example.com')
            assert good['state'] == 'ok' and good['windows'][0]['remaining_percent'] == 90
            (d / 'change').touch()
            changed = mod.query_codex(d, refresh_token=False, expected_email='one@example.com')
            assert changed['state'] == 'error' and 'windows' not in changed
        print('PASS: isolated child auth/endpoint; identity checked before quota read and again before publishing')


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
        (folder / '.fh-disabled').touch()
        assert batch('--opening')[0]['limits']['stale']
        data = subprocess.run([bin_dir / 'fh-slots-json', '--cache-only', '--count', '3'],
                              env=env, capture_output=True, timeout=6, text=True, check=True)
        profiles = json.loads(data.stdout)
        assert profiles[0]['disabled'] is True and profiles[0]['subscription_expires_at'] is None
        assert profiles[0]['limits']['source'] == 'codex' and profiles[0]['limits']['stale']
        assert profiles[1]['disabled'] is False and profiles[1]['limits']['source'] is None
        assert (h / 'requests').read_text().splitlines() == ['0', '0', '0', '1']
        (folder / '.fh-disabled').unlink()
        link_lock = folder / '.limits-link.lock'
        link_lock.unlink()
        os.mkfifo(link_lock)
        # The malformed lock must fail promptly, never open the provider.
        assert batch('--opening')[0]['limits']['state'] == 'ok'
        link_lock.unlink()
        refresh_lock = h / '.config/freehand-multi/refresh.lock'
        refresh_lock.unlink()
        os.mkfifo(refresh_lock)
        assert batch('--opening', code=75) is None
        # Even a FIFO with a receiver attached is not a regular lock file.
        reader = os.open(refresh_lock, os.O_RDONLY | os.O_NONBLOCK)
        try:
            assert batch('--opening', code=75) is None
        finally:
            os.close(reader)
        assert (h / 'requests').read_text().splitlines() == ['0', '0', '0', '1']
        print(
            "PASS: refresh on each open, 60s tick, manual refresh, no overlap, skip unlinked and malformed locks"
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
    assert 'windows' not in mod.updated_cache(dict(state='error', detail='account identity changed'), old, 30)
    assert 'windows' not in mod.updated_cache(dict(state='error', detail='no rate limits returned'), old, 30)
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
    test_strict_snapshot()
    test_identity_disabled_backoff()
    test_legacy_cache_identity()
    test_rpc_identity_before_usage()
    test_transient()
    test_timing()
