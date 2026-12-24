# Local checks

From the repository root in Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_manager.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_window.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\tests\test_memory.ps1
```

`test_window.ps1` checks the terminal layout, window and server states, and reopening a slot without stopping its server. It simulates window changes and WSL calls.

From the repository root in WSL:

```sh
sh tests/test_wsl_scripts.sh
python3 tests/test_limits.py
python3 tests/test_reset.py
python3 tests/test_reopen.py
python3 tests/test_agents.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_history.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_auto_chat.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_chat_choice.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_worker_boundary.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_studio.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_seen_sync.py
"$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_browser.py
```

The integration tests require `freehand-ai==0.1.5` installed with uv and a Linux filesystem for temporary directories. The agents suite runs the actual WSL installer against a temporary HOME with binary downloads disabled, a loopback mock model, and a second process. It covers the installation modes, migration, request settings, helper status and cancellation, shared writes, and uninstall. It does not sign in or use a real provider. `test_peer.py` and `test_private.py` are subprocess fixtures, not standalone tests.

The UI test uses temporary WSL and Windows browser profiles. Windows Chrome is expected at its standard location; set `CHROME_EXE` to another Chromium executable's WSL path if needed. The headless test clicks the actual menu and drawer, simulates hover and checks the result; streaming is tested separately by the two-process suite.

## Studio and web controls

Run `powershell.exe -STA -NoProfile -ExecutionPolicy Bypass -File tests/test_studio.ps1` and `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tests/test_next.ps1` on Windows. The Studio harness uses temporary settings and a mock launcher. Run `python3 tests/test_pulse.py` from WSL with Node.js available to simulate Web Audio and the context ring. The agents suite exercises recovery from an injected model error, explicit cancellation and cooperative live transfer across two processes. The Chrome suite additionally checks empty-composer actions and draft preservation.

`test_memory.ps1` uses synthetic Chrome state only. `test_history.py` compares original and optimized history for generated modern and legacy conversations, measures temporary Python allocations for an 8 MiB transcript (not total RSS), and verifies live delivery and reconnect behavior.
