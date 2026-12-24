"""A real web process with a mock browser: no profile, login URL, or user chat is recorded."""

import json
import subprocess
import tempfile
import time
from pathlib import Path


WSL = Path(__file__).resolve().parents[1] / "wsl"


def check(mode):
    with tempfile.TemporaryDirectory(prefix="fh-window-test-") as tmp:
        h = Path(tmp)
        bin_dir = h / ".local/bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "freehand").symlink_to((Path.home() / ".local/bin/freehand").resolve(strict=True))
        env = dict(
            HOME=tmp,
            USER="demo",
            PATH=str(bin_dir) + ":/usr/bin:/bin",
            LANG="C.UTF-8",
            FH_CHAT_MODE=mode,
            FH_SKIP_BINARIES="1",
            FH_SLOT_COUNT="2",
        )
        opts = dict(env=env, cwd=h, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        subprocess.run(["sh", WSL / "install-wsl.sh"], check=True, timeout=15, **opts)
        browser = bin_dir / "fh-open-browser"
        browser.write_text("""#!/bin/sh
case "$1" in http://127.0.0.1:*) echo "$FH_SLOT" >> "$HOME/opened"; case "$1" in *'#'*) echo "${1##*#}" >> "$HOME/hashes";; esac;; *) exit 2;; esac
""")
        browser.chmod(0o700)
        launched = h / "opened"
        command = [bin_dir / "fh-slot", "1"]

        def wait_browser(count):
            for _ in range(120):
                if launched.exists() and len(launched.read_text().splitlines()) >= count:
                    break
                assert process.poll() is None, "web server crashed"
                time.sleep(0.05)
            assert launched.is_file() and launched.read_text().splitlines() == ["1"] * count

        def state():
            data = subprocess.run(
                [bin_dir / "fh-slots-json", "--count", "2", "--cache-only"],
                timeout=5,
                check=True,
                **opts,
            )
            return json.loads(data.stdout)[0]

        assert subprocess.run([*command, "reopen"], timeout=3, **opts).returncode == 3
        process = subprocess.Popen([*command, "web"], **opts)
        try:
            wait_browser(1)
            assert state()["pid"] == process.pid and (h / ".freehand-1/.menu-reopen").is_fifo()
            assert (
                subprocess.run([bin_dir / "fh-slot", "2", "reopen"], timeout=3, **opts).returncode == 3
            )
            subprocess.run([*command, "reopen"], timeout=5, check=True, **opts)
            wait_browser(2)
            subprocess.run([*command, "web"], timeout=5, check=True, **opts)
            wait_browser(3)
            if mode == 'Shared':
                ids=['20261213-121212-abcdef','20261213-121212-123abc']
                for sid in ids:
                    chat=h/'.freehand-shared/sessions'/sid
                    chat.mkdir(parents=True)
                    (chat/'session.json').write_text('{}')
                    subprocess.run([*command,'web'],timeout=5,check=True,
                                   **{**opts,'env':dict(env,FH_OPEN_CHAT=sid)})
                wait_browser(5)
                assert (h/'hashes').read_text().splitlines()==ids
                print('PASS: two parallel chat hashes in same browser profile')
            assert state()["pid"] == process.pid
            subprocess.run([bin_dir / "fh-stop", "1"], check=True, timeout=4, **opts)
            process.wait(timeout=5)
            assert not state()["running"]
            assert subprocess.run([*command, "reopen"], timeout=3, **opts).returncode == 3
        finally:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=6)
        print("PASS", mode, ": 3 opens, same server, second slot isolated, stop and stale pipe handled")


if __name__ == "__main__":
    for mode in ("Shared", "Agents", "Isolated"):
        check(mode)
