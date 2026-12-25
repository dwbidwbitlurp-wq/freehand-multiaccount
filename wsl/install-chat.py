"""Install the optional FH Menu extension. Never remove chats, workers or settings."""

import argparse
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
BIN = HOME / ".local/bin"
ROOT = HOME / ".local/share/fh-agents"
MARKER = ROOT / ".fh-menu-mode"
FILES = (
    "fh-agent",
    "SKILL.md",
    "agents_panel.py",
    "auto_chat.py",
    "auto_settings.py",
    "fh-auto-settings",
    "auto_chat.js",
    "web_language.py",
    "helper_choice.py",
    "freehand-web.py",
    "fast_history.py",
    "chat_choice.py",
    "seen_sync.py",
    "panel.css",
    "transfer.py",
    "transfer.css",
    "transfer.js",
    "pulse.js",
    "pulse.css",
    "panel.js",
    "share.py",
    "shared.py",
)
MODES = ("Isolated", "Agents", "Shared")


def links():
    yield BIN / "fh-agent", ROOT / "fh-agent"
    yield BIN / "fh-auto-settings", ROOT / "fh-auto-settings"
    for home in HOME.glob(".freehand-*"):
        if (
            re.fullmatch(r"\.freehand-[1-9][0-9]*", home.name)
            and home.is_dir()
            and not home.is_symlink()
        ):
            yield home / "skills/agent/SKILL.md", ROOT / "SKILL.md"


def own_link(path, target):
    return path.is_symlink() and path.readlink() == target


def replace(dest, content, perm=0o600):
    import tempfile

    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as out:
        tmp = Path(out.name)
        out.write(content)
    try:
        tmp.chmod(perm)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def install(mode):
    if ROOT.is_symlink() or MARKER.is_symlink():
        sys.exit("Refusing to install into a redirected extension directory.")
    managed = MARKER.is_file()
    automatic = mode == "Keep"
    standalone = (ROOT / "fh-slot.orig").is_file() and own_link(BIN / "fh-agent", ROOT / "fh-agent")
    if automatic:
        if managed:
            mode = MARKER.read_text().strip()
        elif standalone and (HOME / ".freehand-shared/sessions").is_dir():
            mode = "Shared"
        elif (
            any(re.fullmatch(r"\.freehand-[1-9][0-9]*", p.name) for p in HOME.glob(".freehand-*"))
            or (HOME / ".freehand-shared").exists()
        ):
            mode = "Agents"
            print("[WSL] Preserving existing private histories. Use -ChatMode Shared to opt in.")
        else:
            mode = "Shared"
    if mode not in MODES:
        sys.exit("Invalid chat mode. Specify Isolated, Agents or Shared.")
    if mode == "Isolated":
        if managed or standalone:
            for path, target in links():
                if path.parent.resolve() == path.parent and own_link(path, target):
                    path.unlink()
            if managed and MARKER.read_text().strip() != "Isolated":
                for name in (*FILES, "install-chat.py"):
                    (ROOT / name).unlink(missing_ok=True)
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        replace(MARKER, b"Isolated\n")
        print("[WSL] Chat mode: Isolated (extension disabled).")
        return

    if ROOT.exists() and not managed and (ROOT / "fh-agent").exists():
        # Allow upgrades from the standalone FH Menu extension only, not a foreign tool.
        if not standalone:
            sys.exit(f"Existing manual installation found: {ROOT}. Back it up before installing.")
    for path, target in links():
        if path.parent.resolve() != path.parent or (
            (path.is_symlink() or path.exists()) and not own_link(path, target)
        ):
            sys.exit(f"Will not overwrite an existing command or skill: {path}")
    py = (BIN / "freehand").resolve().with_name("python")
    import subprocess

    if (
        not (BIN / "freehand").is_file()
        or not py.is_file()
        or subprocess.run(
            [
                str(py),
                "-I",
                "-c",
                'from freehand import __version__; import sys; sys.exit(__version__ != "0.1.5")',
            ]
        ).returncode
    ):
        if automatic and not managed and not standalone:
            print(
                "[WSL] Extension not installed: freehand-ai 0.1.5 (uv) not found. Using stock isolated slots.",
                file=sys.stderr,
            )
            return
        sys.exit(
            "Agents and Shared require freehand-ai 0.1.5 installed by uv. Use Isolated for other versions."
        )
    sources = Path(__file__).parent / "agents"
    contents = {name: (sources / name).read_bytes().replace(b"\r\n", b"\n") for name in FILES}
    contents["install-chat.py"] = Path(__file__).read_bytes()
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, data in contents.items():
        replace(ROOT / name, data, 0o700 if name in ("fh-agent", "fh-auto-settings") else 0o600)
    for path, target in links():
        if not path.is_symlink():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(target)
    replace(MARKER, (mode + "\n").encode())
    print(f"[WSL] Chat mode: {mode}. Restart existing slots after they finish work.")
    if mode == "Shared":
        print(
            "[WSL] All FH Menu slots in this distribution will share local chat history and deletions."
        )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=(*MODES, "Keep"))
    install(parser.parse_args().mode)
