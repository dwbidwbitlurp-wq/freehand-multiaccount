"""Offline checks, using only temporary profiles and dummy executables."""
import fcntl
import json
import os
import runpy
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

WSL = Path(__file__).resolve().parents[1] / "wsl"


class Control(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        for name in ("fh-profile", "fh-slot", "fh-open-browser", "fh-freehand-web"):
            shutil.copyfile(WSL / name, self.bin / name)
            (self.bin / name).chmod(0o755)
        self.env = {"HOME": tmp.name, "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
        self.slot = self.home / ".freehand-1"
        self.marker = self.slot / ".fh-disabled"

    def call(self, tool, *args, **extra):
        return subprocess.run([str(self.bin / tool), *map(str, args)], cwd=self.home,
                              env={**self.env, **extra}, capture_output=True, text=True, timeout=4)

    def cmd(self, *args, ok=True):
        r = self.call("fh-profile", *args)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def test_default_idempotence_and_mode(self):
        before = self.cmd("status", 1)
        self.assertTrue(before["enabled"])
        self.assertFalse(self.slot.exists())
        row = self.cmd("disable", 1, before["reset_stamp"])
        self.assertTrue(row["disabled"])
        self.assertEqual(0o600, stat.S_IMODE(self.marker.stat().st_mode))
        self.assertTrue(self.cmd("disable", 1, row["reset_stamp"])["disabled"])
        for _ in range(2):
            self.assertTrue(self.cmd("enable", 1, row["reset_stamp"])["enabled"])
        self.assertFalse(self.marker.exists())

    def test_stale_stamp_and_preserved_state(self):
        self.slot.mkdir()
        (self.slot / "settings").write_text("original")
        (self.slot / "auth.json").write_text("dummy not-json")
        stamp = self.cmd("status", 1)["reset_stamp"]
        self.cmd("disable", 1, stamp)
        p = self.slot / "replacement"
        p.write_text("new dummy")
        p.replace(self.slot / "auth.json")
        self.assertEqual("stale_profile", self.cmd("enable", 1, stamp, ok=False)["error"])
        self.assertTrue(self.marker.exists())
        self.cmd("enable", 1, self.cmd("status", 1)["reset_stamp"])
        self.assertEqual("original", (self.slot / "settings").read_text())
        self.assertEqual("new dummy", (self.slot / "auth.json").read_text())

    def test_symlinks_fail_closed(self):
        other = self.home / "elsewhere"
        other.mkdir()
        self.slot.symlink_to(other, target_is_directory=True)
        self.assertTrue(self.cmd("status", 1, ok=False)["disabled"])
        self.assertNotEqual(0, self.call("fh-profile", "check", 1).returncode)
        self.cmd("disable", 1, "0-0-0-0", ok=False)
        self.slot.unlink()
        self.slot.mkdir()
        self.marker.symlink_to(other / "absent")
        row = self.cmd("status", 1)
        self.assertTrue(row["disabled"])
        self.cmd("enable", 1, row["reset_stamp"])
        self.assertFalse(self.marker.is_symlink())
        self.assertEqual([], list(other.iterdir()))

    def test_reset_excludes_switch_but_live_server_does_not(self):
        self.slot.mkdir()
        cfg = self.home / ".config/freehand-multi"
        cfg.mkdir(parents=True)
        stamp = self.cmd("status", 1)["reset_stamp"]
        with (cfg / "slot-1.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual("busy", self.cmd("disable", 1, stamp, ok=False)["error"])
            fcntl.flock(lock, fcntl.LOCK_SH)
            self.assertTrue(self.cmd("disable", 1, stamp)["disabled"])

    def test_disabled_launch_paths_and_login_recovery(self):
        self.cmd("disable", 1, "0-0-0-0")
        for action in ("cli", "web", "reopen", "browser"):
            self.assertEqual(77, self.call("fh-slot", 1, action).returncode)
        self.assertEqual(77, self.call("fh-open-browser", "https://example.invalid", FH_SLOT="1").returncode)
        self.assertEqual(77, self.call("fh-freehand-web", "reopen", FH_SLOT="1", FREEHAND_HOME=str(self.slot)).returncode)
        dummy = self.bin / "freehand"
        dummy.write_text('#!/bin/sh\nprintf "%s:%s" "$1" "$FH_MANAGEMENT_BROWSER"')
        dummy.chmod(0o755)
        self.assertEqual("login:1", self.call("fh-slot", 1, "login").stdout)
        self.assertTrue(self.marker.exists())
        self.assertEqual(0, self.call("fh-profile", "check", 2).returncode)

    def test_native_dispatch_checks_status_before_auth(self):
        class Agent:
            calls = 0
            def credentials(self, force=False):
                self.calls += 1
                return "fixture"
        class ModelError(Exception):
            pass
        pkg = {n: ModuleType(n) for n in ("freehand", "freehand.runtime", "freehand.runtime.agent")}
        pkg["freehand"].__version__ = "0.1.5"
        pkg["freehand.runtime.agent"].Agent = Agent
        pkg["freehand.runtime.agent"].ModelError = ModelError
        with patch.dict(os.environ, self.env), patch.dict("sys.modules", pkg):
            runpy.run_path(str(WSL / "fh-profile"))["install_runtime_guard"](1)
            a = Agent()
            self.assertEqual("fixture", a.credentials())
            stamp = self.cmd("disable", 1, "0-0-0-0")["reset_stamp"]
            with self.assertRaises(ModelError):
                a.credentials()
            self.assertEqual(1, a.calls)
            self.cmd("enable", 1, stamp)
            self.assertEqual("fixture", a.credentials())

    def test_terminal_job_lock_transition(self):
        lock_for_launch = runpy.run_path(str(WSL / "agents/fh-agent"))["lock_for_launch"]
        (self.home / "job.json").write_text('{"state":"running","started":42}')
        lk = self.home / "job.lock"
        with lk.open("w") as owner, lk.open("r") as next_owner:
            fcntl.flock(owner, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "ещё работает"):
                lock_for_launch(next_owner, self.home, True)
            (self.home / "job.json").write_text('{"state":"done","started":42}')
            release = threading.Timer(0.1, lambda: fcntl.flock(owner, fcntl.LOCK_UN))
            release.start()
            try:
                lock_for_launch(next_owner, self.home, True)
            finally:
                release.join()
            with self.assertRaises(BlockingIOError):
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)


if __name__ == "__main__":
    unittest.main()
