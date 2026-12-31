# Freehand Studio & FH Menu · Windows + WSL2

English | [Русский (README.ru.md)](README.ru.md)

Manage [Microsoft Freehand](https://github.com/microsoft/FreeHand) and ChatGPT profiles from one window. Compare remaining quotas, enable or temporarily disable profiles without deleting them, and continue a shared conversation. Control **Auto** centrally with optional chat-specific settings for the main agent and its helpers, and review historical account token statistics. Choose a separate helper model and compare the requested and API-reported model IDs.

- [Download the offline preview with synthetic data](docs/auto-preview.html)

> **New installs share chat history across all FH Menu slots.** For separate histories use `-ChatMode Agents` or `-ChatMode Isolated`. [How it works](#shared-chats-and-subagents)

![Freehand Studio profiles](docs/en-studio-profiles-demo.png)

## Web chat

![Freehand Studio chat with the agent panel open, using demo data](docs/en-studio-chat.png)

Click the **model name** in the composer to change reasoning effort. Click a stop or drag along the scale. Dragging previews levels and commits once on release. Click the name again inside the popover to search models and manage favorites, or type `/model` to open the catalog directly.

![Reasoning effort picker](docs/en-studio-models.png)

In the expanded picker, a teal dot marks the main agent’s current request and a ring marks the last request between calls. “API response” appears only when the API reports the level. Pending selections apply after work and queued messages finish. Available fixed reasoning levels depend on the selected model and connection; the pinned Freehand client uses provider or bundled model metadata, with a fallback when metadata is unavailable. A picker entry is not proof of acceptance by your account. See the current [OpenAI reasoning documentation](https://developers.openai.com/api/docs/guides/reasoning) for supported effort values.

<details>
<summary>Start screen and appearance</summary>

![New chat with project picker and composer](docs/en-studio-start.png)

Open **Settings → Appearance → Freehand Studio** to choose Graphite, Glacier or Dusk. Each palette follows your light, dark or system theme. **Snowflakes** adds gently falling snow over a solid background. The snow stays still if you prefer reduced motion in your system settings. **Auto** runs from December 1 through January 14; choose **On** or **Off** to override it. The web UI extension targets Freehand 0.1.5. Restart the profile’s web server after updating, once active tasks finish.

</details>

<details>
<summary>Features and profile isolation</summary>

- **Separate account and browser settings per slot:**
  - Separate `FREEHAND_HOME` (`~/.freehand-1`, `~/.freehand-2`, …, `~/.freehand-N`, mode `0700`) with `auth.json` (`0600`).
  - Separate `CODEX_HOME` (`~/.freehand-N/codex`, mode `0700`, `cli_auth_credentials_store = "file"`) for isolated per-account rate-limit checks.
  - Separate Chromium browser profiles (`Freehand-1`, `Freehand-2`, …, `Freehand-N`) in a dedicated browser `--user-data-dir`, separate from your personal Chrome/Edge/Brave data directory. Chromium still uses multiple processes internally.
- **Dynamic slot scaling & pagination:**
  - Starts with **10 slots** by default.
  - Scale up or down anytime right inside the console manager (`+` adds 5 slots, `+N` adds `N`, `S 25` sets exact total, up to 500) with automatic pagination (`<` / `>` or arrow keys).
- **Non-blocking 5-hour & weekly rate limits:**
  - Displays live quota remaining (`5ч` / `Нед`) and time until reset next to each account, using the same official `codex app-server` (`account/rateLimits/read`) mechanism that Microsoft Freehand uses in `freehand/limits.py`.
  - An existing, same-account Codex sign-in is used automatically. Freehand 0.1.5's native ChatGPT sign-in cannot itself read these plan windows, even though its interface can show Codex-backed quota data. If no linked sign-in is available, connect quotas using the existing per-slot action. The manager does not reuse another account's authorization or perform a silent login.
  - `fh-menu` shows cached values (`~`) and requests fresh limits every time you open it. Only while the menu is open, it checks again every 60 seconds. Press `T` to pause/resume, `R` to refresh on demand. `-NoAutoRefresh` skips the timer but still checks on open.
  - Each meter shows **remaining** percent and a reset countdown to its right. Yellow means 25% or less, red 5% or less, gray cached. Other window lengths use their own labels instead of the two meters.
  - At most two linked slots are checked concurrently, with no overlapping menu batches. On larger installations each periodic batch selects up to 20 of the oldest entries. Faults and service throttling trigger longer retry intervals.
  - The manager retries a connection failure, timeout or temporary service outage once. If that still fails, the last confirmed reading (under one hour old) appears in gray with its age and reason, e.g. `~сеть 2м`. This is not a current quota. Access and login errors replace the meter instead. After a `429`, menu requests for that slot pause for five minutes, even with `R`.
  - A plan change (such as `PLUS→FREE`) is not proof of subscription expiry. Expiry or account restrictions are shown only on explicit provider signals; sign-in, permission and network errors are separate. The documented account API does not return the current subscription's paid-through date; Studio shows it as unavailable instead of substituting the token expiration or quota reset time.
  - Warns immediately (`[!] другая почта`) if a slot's rate-limit login belongs to a different email than its Freehand login.
- **Launch modes and memory management:**
  - **Smart mode (default):** opens only Freehand for already signed-in slots, avoiding an additional `chatgpt.com` tab, while still opening both tabs for empty/new slots. Memory consumption depends on the browser, conversation and active tasks.
  - Switch anytime (`M`) between **Smart**, **Chrome + Freehand (both tabs)**, and **Chrome only (`chatgpt.com`, without starting a new Freehand server)**.
  - Stop a single slot (`X3`) or all servers (`X`) directly from the manager. Rate-limit reads use at most two workers per batch and clean up their temporary Codex subprocesses after reading.
  - Background Freehand servers launch without cluttering the Windows taskbar with extra console windows.

## Console Manager Preview

```text
  № Окно       СРВ Профиль                   Тариф      5 ч    Сброс    Нед.   Сброс
  1 открыто    ВКЛ account1@example.com      PLUS        78%   2ч 15м     51%   3д 4ч
  2 закрыто    ФОН account2@example.com      PRO         24%      36м      4%   1д 8ч
  3 закрыто    -   account3@example.com      Лимиты: не подкл. (L3)
```

</details>

## Requirements

- **Windows 10 / 11** with **WSL2** and a Linux distribution (e.g. Ubuntu: `wsl --install -d Ubuntu`).
- **Google Chrome**, **Microsoft Edge**, or **Brave** installed on Windows (auto-detected).
- `curl` and `python3` inside WSL2 (preinstalled on Ubuntu).

## Quick Install

1. Clone this repository:
   ```powershell
   git clone https://github.com/dwbidwbitlurp-wq/freehand-multiaccount.git
   cd freehand-multiaccount
   ```
2. Run the installer in PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
   Optional parameters:
   ```powershell
   # Store isolated browser profiles & config on another drive (e.g. D:) and start with 15 slots:
   powershell -ExecutionPolicy Bypass -File .\install.ps1 -DataDir "D:\Freehand" -SlotCount 15

   # Specify WSL distro or browser explicitly:
   powershell -ExecutionPolicy Bypass -File .\install.ps1 -WslDistro "Ubuntu-24.04" -BrowserExe "C:\Program Files\Google\Chrome\Application\chrome.exe"
   ```
3. Press **Win + R → `fh-studio`** or open `Freehand-Studio.cmd` in the installation directory. Run `fh-menu` for the classic console.

### Memory with multiple profiles

In `Shared` and `Agents`, the web UI streams history from the journal, caches derived sidebar titles, streams sidebar search, encodes long history responses in batches without duplicating the whole string in memory, keeps only the latest full cross-profile snapshot for reconnection, pauses live timer ticks in background tabs, and trims free glibc heap pages while idle on Linux (`FH_IDLE_TRIM=0` to disable). If the event gap is too old, Freehand reloads the conversation from disk. This does **not** shorten saved chats or model context. Web launchers set conservative glibc allocation defaults unless you have supplied your own. No extra background service or changes to `.wslconfig`.

**Optional for Google Chrome:** add `-ChromeMemorySaver` to your usual `install.ps1` command, keeping the same `-DataDir` on updates. Studio or the menu will try to set balanced Memory Saver once, when FH Menu's browser is closed and its Chrome data directory has been initialized. For a new installation, open a profile once, close all FH Menu windows, then open it again. Existing performance preferences and your personal browser are left alone. Chrome may reload inactive tabs. Review or change the setting in `chrome://settings/performance` inside FH Menu's Chrome.

## Freehand Studio and Quick Start

Studio supports English and Russian. Both interfaces use the same profiles and settings.

- Studio starts in **dark mode**. Select **⚙ → Тема** to switch to light mode. Your choice is saved.
- **Double-click** a row to open a profile. Use **⋯** to stop its server or connect quotas after signing in to Freehand. **В фоне** means the window is closed but the server is running.
- A profile's on/off control changes its local availability only. Turning it off retains its sign-in, subscription, chats and browser profile, blocks new FH Menu/Studio model launches and excludes it from Auto. In the supported Freehand 0.1.5 runtime it also blocks further model requests through an already-open disabled server; an in-flight request is not forcibly replayed or terminated. Explicit account maintenance remains separate. Turning it back on does not require re-creating the profile. This is not a billing or subscription cancellation control, nor an operating-system access restriction on other clients.
- **Все профили ▾** filters the list. Search by number or email with `Ctrl+F`. **+** opens the first empty profile. If none are free, Studio asks before adding one (up to 500).
- **↻** or `F5` refreshes quotas. While the icon spins, repeated presses do not start another check. Connected profiles hide the link action; a separate sign-in action is available only after an explicit sign-out.
- Account notices replace the meters. A ban or expired subscription requires an explicit service response. After temporary failures, hover over the gray meters marked **Сбой** for the reason and age of the last successful reading.
- **⚙ Настройки** contains launch modes, automatic refresh, profile count, batch actions and the terminal shortcut. Enter `G` in the console to open Studio.

**Quick Start**, `Enter`, `N` and `fh-next` select the next signed-in, available profile with fresh data and **strictly more than 10%** in each available 5h and weekly window. Open or launching windows, errors, mismatched emails, stale and unknown limits are skipped. Wait for a running quota check or cancel the pending selection with Esc. Enter a slot number or double-click a row to choose manually.

The **🔀 (Open any enabled profile)** button to the left of **Quick launch** immediately opens any active signed-in profile without waiting for >10% quota: profiles with displayed limits come first (proving an active account; >10% first, then any displayed limits), followed by signed-in profiles without linked limits, and finally an already-open profile if all are open (disabled, empty, and banned accounts are skipped). Combined with **Global Auto** (which persists across closing Studio and `wsl --shutdown`), you can open any profile with one click and start writing in a new chat while Auto routes and rotates across your queue automatically.

![Profile notices on synthetic accounts](docs/en-studio-status.png)

### Auto and usage statistics in Studio

Open **Auto** in Studio. Choose common settings or a particular chat from the selector, adjust the power toggle and **Profiles and priority**, then click **Save**. **Use global settings** restores inheritance. The **Statistics** tab refreshes the saved account readings about every five minutes while Studio is running; **Refresh** requests a refresh manually, subject to the per-account cooldown.

- [Download the offline preview with synthetic data](docs/auto-preview.html)

![Web Auto settings](docs/en-auto-modal-demo.jpg)

*All screenshots use synthetic data.*

- **Auto** settings provide a single opt-in policy for new shared chats and existing shared chats without their own settings. Auto is off until you explicitly enable it. When enabled with the defaults, the currently available authorized, enabled profiles are selected, with waiting for reset and a five-minute retry interval. You can customize the common queue and ordering. With **Все доступные профили** selected, a genuinely new slot above the previous maximum can enter the queue once its first identity is available. Filling an older empty slot or replacing the identity in a previously bound slot requires an explicit update to the queue; selecting a custom subset disables automatic additions. Both global and individual settings allow selected Freehand sign-ins without a linked Codex meter. A failed or stale linked meter needs a fresh reading. Enabling Auto never submits messages or starts stopped chats.
- A chat's own settings, including a manually selected Off state, override the common policy. Manage these separately in Studio or from the chat. Returning a chat to the common policy allows it to inherit future changes. Changing the common policy does not erase local overrides.
- **Statistics** shows the sum of known account lifetime token counts, the number of distinct accounts observed and a 365-day heatmap. The activity streak uses confirmed activity across the stored history, not just the visible year; for a single account the current provider-reported streak can fill gaps when consistent with the confirmed records. Streaks across separate accounts are never added together. These are provider-reported [Codex account usage](https://developers.openai.com/codex/app-server#7-token-usage-chatgpt) statistics, not a bill, a Web ChatGPT-wide usage guarantee or an approximation derived from percentages. A supported Codex CLI and an existing, matching ChatGPT sign-in are required for refresh; missing counters, partial coverage and stale current-day readings are visibly distinguished, not counted as zero.
- Completed readings are retained locally in `~/.local/share/fh-usage-stats/usage.sqlite3`, independently of slot numbers. Previously recorded usage survives profile disablement, reset or removal; if a blocked or disconnected provider account can no longer return data, its last known reading remains. An account that has never supplied usage cannot be measured retroactively from local files. The calendar uses provider dates in UTC and marks incomplete coverage; a more vivid day represents more known tokens.

A teal ring marks running Auto chats in the sidebar. This respects both Studio defaults and per-chat overrides. Disabling Auto restores the native working dot.

**Archives and sign-in.** Link limits through Codex for the same account to receive new readings. Clearing a slot retains past readings. Signing the same account back into a different slot updates its record rather than adding the old total again. Without a saved database the app cannot reconstruct readings from a lost login.

![Studio Auto](docs/en-studio-auto-advanced-demo.png)

![Usage and archive](docs/en-studio-stats-demo.png)

<details>
<summary>Capture the updated UI with synthetic accounts</summary>

From the repository root on native Windows, run the isolated WPF Studio fixture:

```powershell
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\tests\test_studio.ps1 -ScreenshotDir .\studio-demo-screenshots
```

It captures `studio-profiles-demo.png`, `studio-auto-demo.png`, `studio-auto-advanced-demo.png` and `studio-stats-demo.png` from the real native window using a mock manager. No real accounts are needed.

For an updated actual web-dialog screenshot, run the headless browser fixture from an isolated Freehand 0.1.5 environment with Chromium installed. Choose a new, not-yet-existing PNG filename in an existing directory:

```sh
FH_AUTO_PREVIEW="$PWD/auto-preview.png" "$(dirname "$(readlink -f "$HOME/.local/bin/freehand")")/python" -B tests/test_browser.py
```

With Windows Chrome launched from WSL, choose a writable Windows-mounted path such as `/mnt/c/Users/Name/Pictures/auto-preview.png` instead. The test translates the path for Chrome.

See [local checks](tests/README.md) for the isolated environment and `CHROME_EXE` override.

</details>

### Clear one profile for a different account

1. Let work in that profile finish. Close **FH Menu browser windows** because Chromium keeps the profile index in memory. Leave Studio and your personal browser open.
2. If that slot has an active server, use **⋯ → Остановить сервер** on that row only. Wait for any quota check to finish.
3. Choose **⋯ → Очистить профиль…**. Check the slot number and email, then confirm. Double-click the same row to sign in again.

**Permanent local deletion:** this removes that slot’s Freehand and Codex data, keys, settings, private chats, helper data and browser profile, including saved passwords, cookies, history and bookmarks. Export anything you need first. The provider account, subscription and other slots are not deleted. **In Shared mode the shared chats remain visible to the next account.**

### Sound, context and recovery

- Studio distinguishes loading, a failed profile lookup (retry with F5), and a search with no matches.
- Hover a message or focus its controls with Tab to reveal the time and actions. The space is reserved so the chat stays in place.
- **Shared** profiles share read receipts in `~/.freehand-shared/seen.sqlite3`, separate from chat history. To import older read marks, reopen the updated UI in the profile where you read the chat. Agents and Isolated remain private.
- **ChatGPT plan ring:** reads the local cache every 10 seconds while visible. Auto follows the in-flight request, then the active Auto profile between calls. With Auto off it shows the window profile. Missing or stale readings dim the ring. Link limits to populate the cache. Hovering never contacts the provider.
- Hover over the header ring for the context percentage. Click it to see **last request** usage, the model window and estimated remaining tokens. A dashed ring means no estimate yet. Input may shrink when a long conversation is passed to the model in condensed form. In Shared mode reopen the same chat, not a new one with a similar title.
- The speaker toggles notifications for the open chat. Its arrow opens volume and helper notifications independently of context. Defaults are 80% volume and helper notifications off. Saved preferences take precedence. Browser audio needs an initial interaction on the page. Manual stops are silent.
- Hover over the dedicated agents button for up to four jobs in the current chat, active first. Workspace overview shows job counts by status. The drawer shows model and effort; “настройка” / “setting” identifies an unconfirmed setting rather than a request parameter. When the main agent continues an existing helper (`fh-agent ask`, preserving its context), the card shows a **Round N** badge and the report dialog keeps earlier tasks and replies under **Previous rounds**. Select a job for the report or expand its token count for statistics. Only the launching profile can stop a job.
- With an empty composer, **Продолжить безопасно** appears after a failed or usage-limited turn. It sends a new message asking the model to verify work before continuing, not an automatic replay of the prior command. It cannot roll back side effects; verify important actions yourself.

### Auto routing and per-chat customization

Open a shared web chat and select **Auto** next to the model. The quick control enables or disables automatic routing; advanced settings retain the ability to select reserves, reorder them with ↑ ↓, change priority and the wait interval. When Auto is enabled with the standard policy, waiting for reset is on and all eligible enabled reserves are included. A local chat choice overrides the global Studio policy. Auto requires direct ChatGPT sign-in via OpenAI Responses; a centrally saved policy does not guarantee availability for a particular chat. Unsupported providers or connections use their ordinary native model path instead of routing to ChatGPT profiles. Different chats can use the same profile concurrently. Quick Start and manual launches skip disabled profiles.

The primary profile is separate. Checkboxes and arrows only change reserves. In the default priority mode unmetered profiles follow ready profiles. Manual order works for any row, even while waiting. When the window and request differ, **Окно #4 · API #3** means the current request uses profile 3’s credentials; **Далее #3** indicates the next planned profile. Window 3 need not be open. Chrome storage is separate, but the selected account receives the shared conversation context.

**Приоритет** defaults to eligible profiles with a full five-hour balance, followed by the nearest five-hour reset and then unmetered profiles. Click a period or **Сброс** to change the sort, or use the arrows for manual order. The selected mode persists. Older queues without a saved mode use **Приоритет**.

**Резерв** excludes profiles with 2% or less over five hours or less than 4% weekly. **Ждут сброса** lists these separately, by the reset of the blocking window (the later of the two when both are insufficient). The expected date alone does not establish eligibility.

| Condition | What happens |
|---|---|
| Reserve: below 4% weekly or at most 2% over 5h | Skip this profile when switching. |
| Current: 10% or less over 5h or 2% or less weekly | Select a reserve in the background. Keep the current chat in its original tab; no new window or browser login. |
| 2% or less over 5h or 1% or less weekly | Route subsequent calls from the main agent and helpers to the reserve. |
| Quota updates lost after reserve selection | Switch without waiting for the threshold. |
| Unknown or delayed meter | An explicit quota-exhaustion response can advance to the next selected profile. |

**All** selects all eligible reserves, including those waiting for reset. Cyclic mode also checks those reserves while another profile is working. Verified renewals re-enter the pool without manual selection. **Сброс** sorts by the closest reset for that period. Turning Auto off for this chat stops waiting and preserves the queue, selected interval, priority and existing quota holds as a local Off override. A later enable does not erase a provider restriction or infer a quota reset. With Auto off each agent uses its original server account, unless that profile has been disabled.

The open Auto dialog reads local cache every 10 seconds and listens for chat state changes. It never polls the provider itself. Active and prepared meters update independently, respecting provider backoff. A meter is optional. Temporary failures keep the checkbox selected. Never substitute a different identity when a slot is reused.

A single pass ends with the queue. **Ждать сброса** starts the next pass 5 or 10 minutes after exhaustion. Metered profiles need a fresh available reading. Without a linked meter the response to the actual task determines availability, in both global and per-chat queues. After a quota response with no reset time and no linked meter, a pending task may retry after the selected 5 or 10 minutes. This does not assume the quota has reset. If the provider specifies a reset time or `Retry-After`, the later supplied deadline applies. Resuming sends context and can incur usage; there are no synthetic model probes. An explicit quota rejection can advance to the next selected profile without another five-minute pause when safe, after the required quota checks. Sign in again to restore an expired login.

**Subscription Sharing limit** (`subscription_sharing_usage_limit_exceeded`) is treated as a quota rejection rather than pausing on the same account. Auto immediately rotates to the next eligible selected profile (including profiles without a linked meter, or metered profiles with available quota). It only enters the 5/10 minute cyclic wait if all profiles in the queue are exhausted.

Per-account API errors before output (HTTP 402/403/408/429/5xx, redirects, transient stream errors such as `server_overloaded` or `policy_capacity_unavailable`, temporary 401/auth refresh errors, or account-level access/subscription errors) place that profile on cooldown until the next 5/10 minute cycle (or provider `Retry-After`) and immediately rotate to the next selected profile in the queue. Global network failures before output (DNS failure, connection refused, or dropped stream) wait on the same account for the selected 5/10 minute interval and refresh the meter on wakeup. Prompt-level content/policy/safety refusals, partial output on non-quota failures, and uncertain in-flight tool actions are never replayed across accounts. Idle, stopped, or previously failed chats are never restarted by Studio Auto settings until a live turn or new message is sent.

**Check now** requests a one-time check while waiting. It does not change the mode or postpone the scheduled check. Limited to once per minute per chat, respecting provider deadlines and the cooldown for quota errors without a reset date. To select **Single pass** in chat, turn off **Wait for reset**.

No fixed cycle count applies to a live turn. Stop cancels the turn; disabling Auto ends the wait. Keep the original server running. Agent start times are shown in the preview, drawer and report; hover for the date and seconds.

**Keep the original server running.** Each agent saves a local recovery point at `.state/fh-handoff.json` on handoff. Public text interrupted by an explicit quota failure can be continued, but ambiguous tool events are not automatically replayed. Data never sent by the service cannot be recovered. Select authorized accounts only: each may receive the working context and incur usage.

**Another window.** **Настроить авто** opens settings without changing accounts. Type a plain-text follow-up and choose **После ответа** to send it once after the current turn succeeds, using the active routing settings. Keep the tab open. An error or stop leaves the text in the draft.

### Model and reasoning effort

- On the same service, a shared chat remembers the selected model and supported reasoning effort across profiles and restarts. Hover previews; click or release the slider to save without sending a message. During a response the change waits until the entire turn finishes. An ordinary effort selection can also become the default for new chats on the current profile's matching connection.
- **Агенты → Модель** chooses the model for new helpers in this chat only. With direct ChatGPT sign-in, the picker queries OpenAI for the selected profile. The report distinguishes requested model, sent effort and API-reported model ID when provided. The latter is a provider label, not independent verification.
- Running helpers retain their settings. New helpers normally inherit the active regular effort if their model supports it; experimental web-only settings do not automatically propagate to helpers. Use `fh-agent models` and `fh-agent start review 'Review changes' --model MODEL_ID --effort high` for a one-off supported choice. From another profile use `fh-agent list --shared` and `fh-agent result --slot 2 review`.

## Shared chats and subagents

**Fresh installations enable Shared mode automatically.** Open `fh-menu` and choose a slot as usual. In the Freehand UI, look for the **Общие · #N** badge. Start a chat in one slot and open the same chat in another. No export button, additional service or separate extension setup is required. Only one slot can write to a conversation at a time. Automatic account switching requires opting into Auto.

| `-ChatMode` | Interactive history | Helpers and web panel |
|---|---|---|
| `Shared` | One local history across **all** slots in this WSL distribution and Linux user | Yes |
| `Agents` | Private to each slot | Yes |
| `Isolated` | Private to each slot | No (stock Freehand) |
| `Keep` (default) | Keep the installed mode. Fresh: `Shared`. Pre-extension profiles: `Agents` to avoid unexpected disclosure. | Depends on mode |

**Before enabling Shared:** all participating slots can read messages, attachments, command results and helper reports. Continuing a chat sends its working context to the selected slot's model/provider. Titles, archiving **and deletion** are shared too. Use `Agents` or `Isolated` for unrelated projects or accounts. Logins, browser profiles and worker processes stay separate.

For an existing installation, finish active turns and stop the old servers with `X` in the manager. Pull the update and run the installer again in PowerShell, using the same `-DataDir` and `-WslDistro` if customized:

```powershell
git pull --ff-only
powershell -ExecutionPolicy Bypass -File .\install.ps1 -ChatMode Shared
```

Open the slots again. Shared mode imports previous interactive chats once, preserving the original files. Subsequent edits made in older isolated windows are **not** merged. Project settings remain local. Old snapshots for undo are not transferred. `freehand` outside the manager, `-p` automation and the ChatGPT website do not use the shared conversation list.

### Helpers

- Ask normally, or type `/agent Review the project without editing files` in a Freehand chat. The model can also discover `fh-agent --help` through its existing Bash tool. The extension adds a one-line hint, not a workflow.
- Hover over the branch icon in the upper right for a quick view. Click the icon to inspect tasks, public steps, model, effort, duration, calls, token counts, results and previous rounds of reused helpers (`fh-agent ask`). Only the launching profile can stop its own active helpers. The panel follows Studio's language (English or Russian).
- Helpers share the launching slot’s project files and permissions. Usage is charged to the selected account for each request. They have separate contexts and do not receive the whole parent chat. Avoid overlapping edits. No model is called just to synchronize history.

**Compatibility:** the extension uses internal interfaces of `freehand-ai==0.1.5` installed via `uv` (Python 3.12). Clean installs select that version; existing installations are not downgraded. If running a different version, use `-ChatMode Isolated`. The manager does not modify the installed Freehand package. Reinstalling with `-ChatMode Isolated` disables the extension without deleting the shared store. Restart servers after mode changes.

## Daily Usage

### Inside the Console Manager (`fh-menu`)

The menu matches profiles by slot number to open Chromium browser windows on Windows. Minimized windows still count as open. `Окно` shows the window state and `СРВ` shows the Freehand server state.

After you close a profile’s last window, its server may keep running in the background (`закрыто` / `ФОН`). Enter the same number again (`2` in the preview) to reopen the window **without `X`** or interrupting active tasks.

If the server started before the update, you may need to restart it once. Wait for its tasks to finish, then enter `X2` followed by `2` for slot 2.

| Key | Action |
|---|---|
| `1`..`N` | Open a specific slot by number |
| `N` or `Enter` | Open the next available slot with >10% remaining |
| `G` | Open the Studio window |
| `E` | Open the next **empty** slot to sign in / register a new account |
| `A` | Load available enabled configured slots sequentially (with a 3s pause between windows) |
| `L` / `L1`..`LN` | Link 5h/weekly rate limits for the next signed-in slot or slot `N` (complete OAuth in that slot's browser profile if needed) |
| `T` | Pause/resume the automatic one-minute refresh |
| `R` | Refresh statuses and re-fetch live limits in the background (non-blocking) |
| `+` / `+N` | Add 5 slots (or `N` slots, e.g. `+10`) |
| `S N` | Set exact total slot count (e.g. `S 25`, range `1..500`) |
| `<` / `>` (or `←` / `→`) | Switch pages when you have more than 10 slots |
| `M` | Cycle RAM mode: **Smart** → **Chrome + Freehand** → **Chrome only** |
| `X` / `X1`..`XN` | Stop all Freehand background servers or only slot `N` |
| `Q` | Exit the manager (open browser windows and Freehand servers keep running) |

### CLI Shortcuts (PowerShell / CMD / `Win + R` / WSL)

- `fh-menu` — open the interactive console manager
- `fh-next` / `fh-new` / `fh-all` — progressive launchers
- `fh-status` / `fh-status --fresh` — print all slot statuses & rate limits
- `fh-usage-stats --json` — show the local account-usage summary; `fh-usage-stats --refresh` requests a bounded refresh of already linked accounts
- `fh-profile status N` — show a slot's local availability (the Studio row provides its guarded on/off control)
- `fh-slot <N> <web|cli|login|limits|browser>` — run any slot `1..500` directly
- `fh1`..`fh10`, `fh1-login`..`fh10-login`, `fh1-limits`..`fh10-limits`, `fh1-browser`..`fh10-browser`, `fh1-cli`..`fh10-cli` — quick aliases for slots 1–10

## First-Time Account Setup

1. Open an empty slot (`E` or `1`).
2. Sign into ChatGPT Account #1 in the `chatgpt.com` tab.
3. Switch to the **Freehand** tab in the **same** browser window → click **ChatGPT → Sign in with ChatGPT** and approve.
4. If the matching Codex authorization already exists, its limits and supported account usage can be read without another sign-in. Otherwise, for those features, press **`L1`** (or **`L`**) and complete the required OAuth prompts in that same browser window.
5. Repeat for additional accounts in slots `2`, `3`, … — **1 browser profile window = 1 ChatGPT account**.

> **WSL paths note:** Because Freehand runs inside WSL2 Linux, Windows paths like `C:\Users\Name\project` are accessed as `/mnt/c/Users/Name/project` (or `/mnt/d/...`). For general chats, choose **Conversation (Its own folder)** in Freehand.

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```
By default, your saved accounts (`~/.freehand-*`) and browser profiles (`browsers/`) are preserved. Pass `-RemoveData` to also remove the Windows `browsers/` folder and `config.json`.

## Security & Privacy

See [SECURITY.md](SECURITY.md). In brief:
- Credential files are stored locally (`~/.freehand-N/auth.json` and `~/.freehand-N/codex/auth.json`, mode `0600`, inside `0700` dirs); provider requests use the applicable authorization.
- Local Freehand servers listen exclusively on `127.0.0.1` and never save `?token=` URLs to disk.
- Browser profile isolation separates cookies and sessions only — it does **not** change your IP address or bypass provider policies or workspace restrictions (`3p_login_workspace_scope_denied`).

## License

[MIT](LICENSE)
