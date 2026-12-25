#!/usr/bin/env python3
"""Offline integration for installed-style Codex usage RPC; never reads real profiles."""
import datetime as dt
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import time
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "wsl/fh-usage-stats"
TODAY = dt.datetime.now(dt.timezone.utc).date()
D0, D1, D2 = [(TODAY - dt.timedelta(days=i)).isoformat() for i in range(3)]
MOCK = r"""
import json, os, sys
from pathlib import Path
p = Path(os.environ["CODEX_HOME"])
assert p.parent.parent == Path.home()
assert not any(x in os.environ for x in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"))
data = json.loads((p / "mock.json").read_text())
reads = 0
for line in sys.stdin:
    msg = json.loads(line)
    m = msg["method"]
    with (Path.home() / "rpc.log").open("a") as log:
        log.write(json.dumps([p.parent.name, m])+"\n")
    if m == "initialized":
        continue
    if m == "initialize":
        out = {}
    elif m == "account/read":
        assert msg["params"] == {"refreshToken": False}
        reads += 1
        email = data.get("after_email", data["email"]) if reads > 1 else data["email"]
        out = {"account": {"type": data.get("type","chatgpt"), "email": email}}
    elif m == "account/usage/read":
        assert "params" not in msg
        if "error" in data:
            print(json.dumps({"id": msg["id"], "error": {"code": data["error"], "message": "SENSITIVE_RAW"}}), flush=True)
            continue
        out = data["usage"]
        if data.get("replacement"):
            (p.parent/"auth.json").write_text(json.dumps(data["replacement"]))
    else:
        raise AssertionError(m)
    print(json.dumps({"id": msg["id"], "result": out}), flush=True)
"""


def auth(email, subject):
    return {"active": "a", "accounts": {"a": {"issuer": "https://fake.test",
            "subject": subject, "email": email, "refresh_token": "SENSITIVE_REFRESH",
            "access_token": "SENSITIVE_ACCESS"}}}


def usage(lifetime, buckets, streak=None):
    return {"summary": {"lifetimeTokens": lifetime, "currentStreakDays": streak},
            "dailyUsageBuckets": None if buckets is None else
            [{"startDate": d, "tokens": n} for d, n in buckets.items()]}


def test_usage_stats():
    with tempfile.TemporaryDirectory(prefix="fh-stats-") as temp:
        home = Path(temp).resolve()
        binary = home / ".local/bin/codex"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!" + sys.executable + "\n" + MOCK)
        binary.chmod(0o700)
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8",
               "OPENAI_API_KEY": "SENSITIVE_FAKE", "CODEX_API_KEY": "SENSITIVE_FAKE",
               "OPENAI_BASE_URL": "https://fake.test"}
        dbfile = home / ".local/share/fh-usage-stats/usage.sqlite3"
        conf = home / ".config/freehand-multi"
        conf.mkdir(parents=True)

        def slot(n, email, subject, linked=True, **mock):
            p = home / f".freehand-{n}"
            p.mkdir(exist_ok=True)
            (p / "auth.json").write_text(json.dumps(auth(email, subject)))
            if linked:
                c = p / "codex"
                c.mkdir(exist_ok=True)
                (c / "auth.json").write_text("{}")
                (c / "mock.json").write_text(json.dumps({"email": email, **mock}))
            return p

        def cli(*args):
            p = subprocess.run([sys.executable, str(CLI), "--json", *args],
                               env=env, text=True, capture_output=True, timeout=15)
            assert p.returncode == 0, (p.stdout, p.stderr)
            assert "SENSITIVE" not in p.stdout + p.stderr
            r = json.loads(p.stdout)
            assert r["source"] == "codex_account_usage" and len(r["days"]) == 365
            return r

        def calls(method):
            log = home / "rpc.log"
            return [s for s, m in map(json.loads, log.read_text().splitlines())
                    if m == method] if log.exists() else []

        def age():
            with sqlite3.connect(dbfile) as db:
                db.execute("UPDATE accounts SET last_attempt=0,last_scan=0")

        def day(r, d):
            return next(x for x in r["days"] if x["date"] == d)

        r = cli()
        assert r["accounts"] == 0 and r["lifetime_tokens"] is None and r["streak"] is None
        a = slot(1, "a@example.com", "subject-a", usage=usage(999, {D0: 999}))
        (a / "codex/mock.json").write_text(json.dumps({"email": "wrong@example.com",
                                                       "usage": usage(999, {D0: 999})}))
        slot(2, "a@example.com", "subject-a", usage=usage(100, {D0: 5, D1: 10, D2: 0}))
        slot(3, "c@example.com", "subject-c", linked=False)
        b = slot(4, "b@example.com", "subject-b", usage=usage(200, {D0: 4, D1: 3, D2: 2}))
        (b / ".fh-disabled").touch()
        slot(6, "api@example.com", "subject-api", type="apiKey", usage=usage(999, {D0: 999}))
        r = cli("--count", "2")
        assert r["accounts"] == 4 and r["lifetime_tokens"] is None and not calls("account/read")
        r = cli("--refresh", "--count", "2")
        assert r["accounts"] == 4 and r["lifetime_tokens"] == 300
        assert r["accounts_with_usage"] == 2 and r["streak"] == 3
        assert day(r, D0) == dict(date=D0, tokens=9, known_accounts=2, partial=True)
        assert sorted(calls("account/usage/read")) == [".freehand-2", ".freehand-4"]
        assert cli("--refresh")["lifetime_tokens"] == 300 and len(calls("account/usage/read")) == 2
        age()
        assert cli("--refresh")["lifetime_tokens"] == 300 and len(calls("account/usage/read")) == 4

        # Corrected totals replace a snapshot, not the historical record for removed accounts.
        shutil.rmtree(home / ".freehand-1")
        shutil.rmtree(home / ".freehand-2")
        slot(2, "replacement@example.com", "subject-new", usage=usage(50, {D0: 0, D1: 1}))
        slot(4, "b@example.com", "subject-b", usage=usage(None, {D0: 1, D2: 0}))
        age()
        r = cli("--refresh")
        assert (r["accounts"], r["current_accounts"], r["lifetime_tokens"], r["states"]["archived"]) == (5,4,350,1)
        assert [day(r, d)["tokens"] for d in (D0, D1, D2)] == [6,14,0]

        slot(4, "b@example.com", "subject-b", error=-32601)
        slot(2, "replacement@example.com", "subject-new",
             usage={"summary": {"lifetimeTokens": True}, "dailyUsageBuckets": [
                 {"startDate": D0, "tokens": 5}, {"startDate": D0, "tokens": 6}]})
        age()
        r = cli("--refresh")
        assert r["lifetime_tokens"] == 350 and day(r, D0)["tokens"] == 6
        assert r["states"]["unsupported"] == 1 and r["states"]["unavailable"] == 1

        slot(4, "b@example.com", "subject-b", usage=usage(800000, {D0: 8000}),
             after_email="wrong@example.com")
        slot(2, "replacement@example.com", "subject-new", usage=usage(900000, {D0: 9000}),
             replacement=auth("different@example.com", "subject-different"))
        age()
        r = cli("--refresh")
        assert r["lifetime_tokens"] == 350 and r["states"]["mismatch"] == 2 and day(r,D0)["tokens"] == 6

        slot(2, "different@example.com", "subject-different", usage=usage(40, {D0: 1}))
        slot(4, "b@example.com", "subject-b", usage=usage(210, {D0: 2, D1: 5}))
        age()
        r = cli("--refresh")
        assert (r["accounts"],r["lifetime_tokens"],day(r,D0)["tokens"]) == (6,400,8)
        slot(11, "old@example.com", None, usage=usage(66, {D0: 7}))
        assert cli("--refresh")["lifetime_tokens"] == 466
        slot(11, "old@example.com", "upgraded", usage=usage(70, {D0: 8}))
        assert cli()["accounts"] == 7 and cli()["lifetime_tokens"] == 466
        age()
        r = cli("--refresh")
        assert (r["accounts"], r["lifetime_tokens"],day(r,D0)["tokens"]) == (7,470,16)
        age()
        before = len(calls("account/read"))
        with (conf / "refresh.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            assert cli("--refresh")["refreshing"]
        with (dbfile.parent / "writer.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            assert cli()["refreshing"] and cli()["lifetime_tokens"] == 470
        assert len(calls("account/read")) == before
        # A provider denial ends this identity's batch. A duplicate profile
        # must not be used to work around a restriction or count it twice.
        slot(2, "different@example.com", "subject-different", error=403)
        slot(12, "different@example.com", "subject-different", usage=usage(100000, {D0: 999}))
        age()
        r = cli("--refresh")
        assert r["lifetime_tokens"] == 470 and r["states"]["denied"] == 1
        assert ".freehand-12" not in calls("account/usage/read")
        # The app-server may report the same email for two distinct subjects.
        # account/read supplies no stable subject; do not attribute either
        # newly fetched snapshot to the wrong local record.
        slot(13, "different@example.com", "another-subject", usage=usage(200000, {D0: 990}))
        age()
        r = cli("--refresh")
        assert r["accounts"] == 8 and r["lifetime_tokens"] == 470
        assert r["states"]["mismatch"] == 2 and ".freehand-13" not in calls("account/usage/read")

        # An unfinished line must hit the RPC deadline without extra threads
        # doing any statistics work after the subprocess exits.
        binary.write_text("#!" + sys.executable + "\nimport os,time,sys\n"
                          "open(os.path.join(os.environ['HOME'],'stalled.pid'),'w').write(str(os.getpid()))\n"
                          "sys.stdout.write('{');sys.stdout.flush();time.sleep(12)\n")
        script = ("import runpy,sys,time; from pathlib import Path; "
                  "f=runpy.run_path(sys.argv[1]); start=time.monotonic()\n"
                  "try: f['query_codex'](Path.home()/'.freehand-4','b@example.com',start+0.4)\n"
                  "except f['RPCError'] as e: assert e.state=='error'\n"
                  "else: raise AssertionError('partial provider response accepted')\n"
                  "assert time.monotonic()-start<2.5")
        subprocess.run([sys.executable, "-c", script, str(CLI)], check=True, env=env, timeout=4)
        assert not Path("/proc", (home / "stalled.pid").read_text()).exists()
        assert all(x not in dbfile.read_bytes() for x in
                   (b"example.com",b"subject-a",b"SENSITIVE",b"access_token",b"refresh_token"))
        assert stat.S_IMODE(dbfile.stat().st_mode) == 0o600
        assert stat.S_IMODE(dbfile.parent.stat().st_mode) == 0o700
        print("PASS usage statistics: CLI, registration, deduplication, cross-check, null/correction, archive, relink, lock, denial, partial-frame timeout, privacy")


@contextlib.contextmanager
def fixture():
    """Independent mock service and cache; no genuine slot, home or provider I/O."""
    with tempfile.TemporaryDirectory(prefix="fh-stats-extra-") as temp:
        home = Path(temp).resolve()
        binary = home / ".local/bin/codex"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!" + sys.executable + "\n" + MOCK)
        binary.chmod(0o700)
        conf = home / ".config/freehand-multi"
        conf.mkdir(parents=True)
        dbfile = home / ".local/share/fh-usage-stats/usage.sqlite3"
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}

        def slot(n, response):
            p = home / f".freehand-{n}/codex"
            p.mkdir(parents=True, exist_ok=True)
            email = f"user{n}@example.com"
            (p.parent / "auth.json").write_text(json.dumps(auth(email, f"subject-{n}")))
            (p / "auth.json").write_text("{}")
            (p / "mock.json").write_text(json.dumps({"email": email, "usage": response}))

        def cli(*args):
            p = subprocess.run([sys.executable, str(CLI), *args], env=env,
                               text=True, capture_output=True, timeout=15)
            assert p.returncode == 0, (p.stdout, p.stderr)
            return json.loads(p.stdout)

        def age():
            # Move scheduler timestamps only, preserving order and the real
            # observation date. The next refresh supplies fresh observations.
            with sqlite3.connect(dbfile) as db:
                db.execute("UPDATE accounts SET last_attempt=last_attempt-301,last_scan=last_scan-301")

        yield home, conf, dbfile, slot, cli, age


def test_streak_and_current_bucket_freshness():
    with fixture() as (_, _, dbfile, slot, cli, age):
        buckets = {(TODAY - dt.timedelta(days=i)).isoformat(): 1 for i in range(370)}
        buckets[(TODAY - dt.timedelta(days=370)).isoformat()] = 0
        slot(1, usage(370, buckets))
        r = cli("--refresh")
        assert len(r["days"]) == 365 and r["streak"] == 370 and r["streak_source"] == "calendar"
        assert not r["streak_partial"] and not r["stale"] and r["fresh_accounts"] == 1
        assert r["days"][-1]["tokens"] == 1 and not r["days"][-1]["partial"]
        slot(1, usage(371, {}))
        age()
        r = cli("--refresh")
        assert r["lifetime_tokens"] == 371 and r["streak"] == 370 and r["streak_partial"]
        assert r["partial"] and r["stale"] and r["fresh_accounts"] == 0 and r["states"] == {"partial": 1}
        assert r["days"][-1] == {"date": D0, "tokens": 1, "known_accounts": 1,
                                 "partial": True, "cached_accounts": 1}
        assert r["days"][-2] == {"date": D1, "tokens": 1, "known_accounts": 1, "partial": False}
        # A corrected zero is a genuine observation, not inferred from omission.
        slot(1, usage(371, {D0: 0}))
        age()
        r = cli("--refresh")
        assert r["streak"] == 369 and not r["streak_partial"]
        assert r["days"][-1]["tokens"] == 0 and not r["days"][-1]["partial"] and not r["stale"]
        # A fresh day's value can coexist with an unavailable lifetime value.
        slot(1, usage(None, {D0: 2}))
        age()
        r = cli("--refresh")
        assert r["streak"] == 370 and not r["streak_partial"]
        assert r["fresh_accounts"] == 0 and r["stale"] and not r["days"][-1]["partial"]
        # Freshness cannot remain green after the per-date cache expires.
        with sqlite3.connect(dbfile) as db:
            db.execute("UPDATE days SET seen=seen-4000 WHERE date=?", (D0,))
        r = cli()
        assert r["days"][-1]["partial"] and r["days"][-1]["cached_accounts"] == 1

        # A bucket captured yesterday before UTC midnight may also omit later
        # spending. Keep its known value marked cached until re-observed.
        midnight = (TODAY - dt.date(1970, 1, 1)).days * 86400
        with sqlite3.connect(dbfile) as db:
            db.execute("UPDATE days SET seen=? WHERE date=?", (midnight - 10, D1))
        r = cli()
        assert r["days"][-2]["tokens"] == 1 and r["days"][-2]["partial"]
        assert r["days"][-2]["cached_accounts"] == 1
        slot(1, usage(372, {D0: 2, D1: 2}))
        age()
        r = cli("--refresh")
        assert r["days"][-2]["tokens"] == 2 and not r["days"][-2]["partial"]
        assert r["streak"] == 370 and not r["streak_partial"]

    with fixture() as (_, _, _, slot, cli, age):
        # A single server-authoritative streak can fill absent history, rather
        # than treating unknown daily buckets as a broken or zero streak.
        slot(1, usage(200, None, 12))
        r = cli("--refresh")
        assert r["streak"] == 12 and r["streak_source"] == "provider" and not r["streak_partial"]
        assert r["stale"] and r["partial"] and r["days"][-1]["tokens"] is None
        # A previous provider streak does not stay current after a later
        # response omits it. Invalid/non-integer streaks are also unknown.
        slot(1, usage(210, None, True))
        age()
        r = cli("--refresh")
        assert r["streak"] is None and r["streak_partial"] and r["streak_source"] is None
        slot(1, usage(220, None, 12))
        slot(2, usage(100, None, 40))
        age()
        r = cli("--refresh")
        assert r["streak"] is None and r["lifetime_tokens"] == 320
        # Two accounts' date buckets prove a union of consecutive known days,
        # never the sum/max of individual provider streak lengths.
        slot(1, usage(220, {D0: 3}, 12))
        slot(2, usage(100, {D1: 4}, 40))
        age()
        r = cli("--refresh")
        assert r["streak"] == 2 and r["streak_source"] == "calendar" and r["streak_partial"]

    with fixture() as (_, _, _, slot, cli, age):
        # A provider summary cannot contradict a recorded complete zero in
        # the elapsed calendar or override longer locally confirmed history.
        slot(1, usage(210, {D0: 5, D1: 0}, 12))
        r = cli("--refresh")
        assert r["streak"] == 1 and r["streak_source"] == "calendar" and r["streak_partial"]
        slot(1, usage(210, {D0: 5, D1: 5}, 1))
        age()
        r = cli("--refresh")
        assert r["streak"] == 2 and r["streak_source"] == "calendar" and r["streak_partial"]
    print("PASS usage streak: full 370-day history, partial/cached latest bucket, fresh correction, provider fallback, no cross-account streak sum")


def test_archive_relink():
    with fixture() as (home, _, _, slot, cli, age):
        slot(1, usage(350, {D0: 12}))
        original = cli("--refresh")
        assert original["accounts"] == 1 and original["lifetime_tokens"] == 350
        renamed = home / ".freehand-18"
        (home / ".freehand-1").rename(home / "removed")
        saved = cli()
        assert saved["states"]["archived"] == 1 and saved["current_accounts"] == 0
        assert saved["lifetime_tokens"] == 350 and saved["days"][-1]["tokens"] == 12
        (home / "removed").rename(renamed)
        age()
        back = cli("--refresh")
        assert back["accounts"] == back["current_accounts"] == 1
        assert back["lifetime_tokens"] == 350 and back["days"][-1]["tokens"] == 12
    print("PASS deleted slot archived; same account in another slot restores totals once")


def test_old_cache_migration():
    with fixture() as (_, _, dbfile, slot, cli, _):
        slot(1, usage(75, {D0: 6}))
        dbfile.parent.mkdir(parents=True)
        who = hashlib.sha256(json.dumps(["subject", "https://fake.test", "subject-1"],
                                        separators=(",", ":")).encode()).hexdigest()
        email = hashlib.sha256(json.dumps(["email", "user1@example.com"],
                                          separators=(",", ":")).encode()).hexdigest()
        now = time.time()
        with sqlite3.connect(dbfile) as db:
            db.executescript("""
                CREATE TABLE accounts(id TEXT PRIMARY KEY,email_hash TEXT NOT NULL,stable INTEGER NOT NULL,
                 first_seen REAL NOT NULL,last_attempt REAL,last_seen REAL,lifetime_tokens INTEGER,
                 lifetime_seen REAL,days_seen REAL,state TEXT NOT NULL DEFAULT 'pending');
                CREATE TABLE days(account TEXT REFERENCES accounts(id) ON UPDATE CASCADE,date TEXT NOT NULL,
                 tokens INTEGER NOT NULL,PRIMARY KEY(account,date));
            """)
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?,?,?,?,?)", (who,email,1,now,0,now,70,now,now,"ok"))
            db.execute("INSERT INTO days VALUES(?,?,?)",(who,D0,5))
            db.execute("INSERT INTO days VALUES(?,?,?)",(who,D1,4))
        r = cli()
        assert r["accounts"] == 1 and r["lifetime_tokens"] == 70 and r["stale"]
        assert r["days"][-1]["cached_accounts"] == 1 and r["days"][-2]["tokens"] == 4
        r = cli("--refresh")
        assert r["lifetime_tokens"] == 75 and r["days"][-1]["tokens"] == 6 and r["days"][-2]["tokens"] == 4
        assert not r["stale"] and not r["days"][-1]["partial"]
    print("PASS usage migration: old immutable totals retained; mutable date re-observed before marked fresh")


def test_busy_slots_do_not_starve_healthy_account():
    with fixture() as (home, conf, dbfile, slot, cli, age):
        for n in range(1, 22):
            slot(n, usage(n, {D0: n}))
        with contextlib.ExitStack() as locks:
            for n in range(1, 21):
                handle = locks.enter_context((conf / f"slot-{n}.lock").open("a"))
                fcntl.flock(handle, fcntl.LOCK_EX)
            r = cli("--refresh")
            assert r["accounts"] == 21 and r["lifetime_tokens"] is None
            with sqlite3.connect(dbfile) as db:
                assert db.execute("SELECT COUNT(*) FROM accounts WHERE last_scan IS NOT NULL "
                                  "AND last_attempt IS NULL").fetchone()[0] == 20
                assert db.execute("SELECT COUNT(*) FROM accounts WHERE last_scan IS NULL").fetchone()[0] == 1
            # Even while the first twenty remain busy, the next refresh must
            # reach the twenty-first account, not re-select the same batch.
            r = cli("--refresh")
            assert r["lifetime_tokens"] == 21 and r["accounts_with_usage"] == 1
            calls = [s for s, m in map(json.loads, (home / "rpc.log").read_text().splitlines())
                     if m == "account/usage/read"]
            assert calls == [".freehand-21"]
            with sqlite3.connect(dbfile) as db:
                assert db.execute("SELECT COUNT(*) FROM accounts WHERE last_attempt IS NOT NULL").fetchone()[0] == 1
            r = cli("--refresh")
            assert r["lifetime_tokens"] == 21
        # Accounts recover naturally after a short scheduling cooldown.
        age()
        r = cli("--refresh")
        assert r["accounts_with_usage"] >= 20
        r = cli("--refresh")
        assert r["accounts_with_usage"] == 21 and r["lifetime_tokens"] == 231
    print("PASS usage scheduler: 20 persistently locked slots cannot starve the healthy 21st; recovery and provider cooldown preserved")

if __name__ == "__main__":
    test_usage_stats()
    test_streak_and_current_bucket_freshness()
    test_archive_relink()
    test_old_cache_migration()
    test_busy_slots_do_not_starve_healthy_account()
