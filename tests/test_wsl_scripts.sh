#!/bin/sh
# Automated syntax and unit tests for WSL scripts.
set -eu

REPO_ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
WSL_DIR="$REPO_ROOT/wsl"

echo "[1/3] Checking POSIX shell syntax..."
for f in install-wsl.sh fh-open-browser fh-slot fh-refresh-limits agents/fh-auto-settings; do
    sh -n "$WSL_DIR/$f"
    echo "  OK: $f"
done

echo "[2/3] Checking Python syntax..."
for f in fh-slots-json fh-status fh-stop fh-reset fh-profile fh-usage-stats; do
    python3 -c "import py_compile, tempfile, os; fd, p = tempfile.mkstemp(); os.close(fd); py_compile.compile('$WSL_DIR/$f', cfile=p, doraise=True); os.unlink(p)"
    echo "  OK: $f"
done

python3 -B - "$WSL_DIR" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
for src in [root/'install-chat.py', root/'fh-freehand-web', root/'agents/fh-agent', *(root/'agents').glob('*.py')]:
    compile(src.read_bytes(), str(src), 'exec')
print('  OK: chat extension')
PY

echo "[3/3] Running isolated Python unit tests..."
python3 -B - "$WSL_DIR" <<'PY'
import importlib.machinery
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

wsl_dir = Path(sys.argv[1])
loader = importlib.machinery.SourceFileLoader("fh_slots_json", str(wsl_dir / "fh-slots-json"))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)

# Test parse_args
assert mod.parse_args(["--count", "25", "--fresh"]) == (25, True, False, False)
assert mod.parse_args(["--count=15", "--cache-only"]) == (15, False, False, True)
assert mod.parse_args(["--count", "999"]) == (500, False, False, False)
assert mod.parse_args(["--count", "0"]) == (1, False, False, False)

# Test parse_windows
snap = {
    "primary": {"usedPercent": 12.5, "windowDurationMins": 300, "resetsAt": 1900000000},
    "secondary": {"usedPercent": 100.0, "windowDurationMins": 10080, "resetsAt": 1900500000},
}
wins = mod.parse_windows(snap)
assert len(wins) == 2
assert wins[0]["minutes"] == 300 and wins[0]["remaining_percent"] == 87.5
assert wins[1]["minutes"] == 10080 and wins[1]["remaining_percent"] == 0.0

# Test read_freehand_auth on temp folder
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    assert mod.read_freehand_auth(d) == (False, "", "", [])
    (d / "auth.json").write_text(json.dumps({
        "active": "sub-1",
        "accounts": {"sub-1": {"email": "demo@example.com", "plan": "plus", "refresh_token": "tok"}},
        "api_keys": {"OPENAI_API_KEY": "sk-test"}
    }), encoding="utf-8")
    signed, email, plan, keys = mod.read_freehand_auth(d)
    assert signed is True and email == "demo@example.com" and plan == "plus" and keys == ["OPENAI_API_KEY"]

print("  OK: Python unit tests passed.")
PY

echo "All WSL tests passed!"
