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

### Isolated Linux/WSL test environment

To verify the overlay without using real profiles or credentials, create a disposable environment. The dependency installation below downloads Freehand and its dependencies from the package index; the actual tests use local fixtures and mocks, not those services.

```sh
qa=$(mktemp -d)
mkdir -p "$qa/profile/.local/bin" "$qa/cache"
UV_CACHE_DIR="$qa/cache" uv venv --python 3.12 "$qa/venv"
UV_CACHE_DIR="$qa/cache" uv pip install --python "$qa/venv/bin/python" 'freehand-ai==0.1.5'
ln -s "$qa/venv/bin/freehand" "$qa/profile/.local/bin/freehand"
qa_path="$qa/profile/.local/bin:$PATH"
env -i HOME="$qa/profile" PATH="$qa_path" LANG=C.UTF-8 USER=demo SHELL=/bin/bash PYTHONDONTWRITEBYTECODE=1 sh tests/test_wsl_scripts.sh
for test in limits reset reopen agents history auto_chat chat_choice worker_boundary studio seen_sync live_effort profile_boundary profile_control usage_stats pulse; do
    env -i HOME="$qa/profile" PATH="$qa_path" LANG=C.UTF-8 USER=demo SHELL=/bin/bash PYTHONDONTWRITEBYTECODE=1 \
        "$qa/venv/bin/python" -B "tests/test_$test.py" || exit 1
done
```

Keep Node.js on the test `PATH` so the web timing and audio checks actually run. The Unix socket and loopback portions require an environment permitted to bind temporary local endpoints. A skipped check or a blocked local socket is not a pass; record it separately. Windows WPF and the Windows Chrome integration still require their respective native tests. Never use your live profile, model API, real account login, or actual billing data for these tests or for documentation screenshots.

The UI test uses a completely separate temporary Chromium profile. On WSL, Windows Chrome is expected at its standard location; on native Linux, the test can use an installed Chromium executable. Set `CHROME_EXE` to its path if necessary. The headless test clicks the actual menu and drawer, simulates hover and checks the result; streaming is tested separately by the two-process suite. `FH_AUTO_PREVIEW=/absolute/path/to/auto-preview.png` captures the updated Auto dialog from synthetic data. The PNG name must not already exist, and its parent directory must exist. With Windows Chrome launched from WSL, use a writable Windows-mounted path (e.g. `/mnt/c/Users/Name/Pictures/auto-preview.png`); the test translates it for Chrome and verifies a fresh PNG and fixture DOM.

```sh
FH_AUTO_PREVIEW="$PWD/auto-preview.png" "$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_browser.py
```

For four actual synthetic native Windows screenshots, run from the repository root in a Windows environment with WPF:

```powershell
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\tests\test_studio.ps1 -ScreenshotDir .\studio-demo-screenshots
```

This captures `studio-profiles-demo.png`, `studio-auto-demo.png`, `studio-auto-advanced-demo.png` and `studio-stats-demo.png` from the actual WPF Studio harness. It is not a reconstruction using HTML or a screenshot of your own account, and it does not replace the historical screenshots already in the repository. Screenshot export requires native Windows; it has not been run on Linux.

## Release checks for common Auto, profile availability and account statistics

Use synthetic profiles with distinct identities, a deliberate duplicate identity in another slot, an unlinked profile and a fixture for a provider-denied account. Seed deterministic 5-hour and weekly quota responses; no real subscription, OAuth login or provider call is needed.

- Fresh and upgraded installs: common Auto stays off until explicitly enabled. Verify the default selected profiles, reset wait and 5-minute interval; old local queues and manual Off overrides must remain unchanged. New and untouched shared chats inherit common settings. Under the all-profile policy, test first sign-in in a genuinely new higher-numbered slot; confirm that an older empty slot or replaced identity requires explicit selection and a custom subset does not expand. Editing one chat or restoring inheritance must not change another. Verify stale edit/version conflicts between two windows and native passthrough of unsupported providers.
- Profile disablement: no new UI, terminal, CLI or helper launch through that disabled account. Existing work finishes or stops safely at its next guarded boundary; no account, login or history deletion. Re-enable and confirm the original profile is restored without stale-identity leakage. Test disabled, faulty, unlinked, same-slot replacement, provider-denied and throttled cases in routing.
- Quotas: existing same-account link works, a normal Freehand login alone is not presented as a quota-capable independent link; unknown, stale and mismatched values are distinguishable, provider deadlines and backoff are respected, refresh processes do not overlap. Verify that a confirmed exhausted account without reset evidence remains waiting across manual and periodic metadata checks, and that the absent paid-through subscription date is not calculated from login token expiry or quota resets.
- Statistics: mock documented `account/usage/read` replies, verify repeated snapshots replace absolute counters without double-counting, duplicate slots, profile removal/reuse, nullable values, retained readings after denial, partial/stale coverage, UTC-day rollover, streaks beyond the visible year, single-account provider streak fallback, day ordering/intensity and restart persistence. Verify bounded refresh fairness when earlier slots are locked, and that no credential or raw account email appears in the historical store or previews.
- Cross-process and UI: run the existing offline regression checks, new dedicated suites, WPF Studio harness on Windows, and actual headless browser interactions. Capture current Auto UI from synthetic data; keep native screenshots explicitly historical until rendered on the updated app. Check keyboard usage, dark/light themes, reduced motion, disabled controls, refresh/loading/empty/error states and confirmation of a local override. Never mark native-Windows behavior verified on the strength of a Linux mock-up alone.

## Studio and web controls

Run `powershell.exe -STA -NoProfile -ExecutionPolicy Bypass -File tests/test_studio.ps1` and `powershell.exe -NoProfile -ExecutionPolicy Bypass -File tests/test_next.ps1` on Windows. The Studio harness uses temporary settings and a mock launcher. Run `python3 tests/test_pulse.py` from WSL with Node.js available to simulate Web Audio and the context ring. The agents suite exercises recovery from an injected model error, explicit cancellation and cooperative live transfer across two processes. The Chrome suite additionally checks empty-composer actions and draft preservation.

`test_memory.ps1` uses synthetic Chrome state only. `test_history.py` compares original and optimized history for generated modern and legacy conversations, measures temporary Python allocations for an 8 MiB transcript (not total RSS), and verifies live delivery and reconnect behavior.
