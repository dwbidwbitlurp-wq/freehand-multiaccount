# Local checks

From the repository root in Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_manager.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_window.ps1
```

`test_window.ps1` checks the terminal layout, window and server states, and reopening a slot without stopping its server. It simulates window changes and WSL calls.

From the repository root in WSL:

```sh
sh tests/test_wsl_scripts.sh
python3 tests/test_limits.py
python3 tests/test_reopen.py
python3 tests/test_agents.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_browser.py
```

The integration tests require `freehand-ai==0.1.5` installed with uv and a Linux filesystem for temporary directories. The agents suite runs the actual WSL installer against a temporary HOME with binary downloads disabled, a loopback mock model, and a second process. It covers the installation modes, migration, request settings, helper status and cancellation, shared writes, and uninstall. It does not sign in or use a real provider. `test_peer.py` and `test_private.py` are subprocess fixtures, not standalone tests.

The UI test uses temporary WSL and Windows browser profiles. Windows Chrome is expected at its standard location; set `CHROME_EXE` to another Chromium executable's WSL path if needed. The headless test clicks the actual menu and drawer, simulates hover and checks the result; streaming is tested separately by the two-process suite.
