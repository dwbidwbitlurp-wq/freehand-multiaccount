# Freehand Studio & FH Menu · Windows + WSL2

English | [Русский (README.ru.md)](README.ru.md)

Manage [Microsoft Freehand](https://github.com/microsoft/FreeHand) and ChatGPT profiles from one window. Compare remaining quotas, open an available profile and continue a shared conversation. Set an optional **per-chat profile queue** for the main agent and its helpers. Choose a separate helper model and compare the requested and API-reported model IDs.

> **New installs share chat history across all FH Menu slots.** For separate histories use `-ChatMode Agents` or `-ChatMode Isolated`. [How it works](#shared-chats-and-subagents)

![Freehand Studio in dark mode with synthetic profiles](studio-example.png)

## Web chat

![Freehand Studio chat with the agent panel open, using demo data](docs/studio-chat.png)

Click the **model name** in the composer to change reasoning effort. Click a stop or drag along the scale. Dragging previews levels and commits once on release. Click the name again inside the popover to search models and manage favorites, or type `/model` to open the catalog directly.

![Quick effort picker, Persistent mode and searchable catalog](docs/studio-models.png)

In the expanded picker, a teal dot marks the main agent’s current request and a ring marks the last request between calls. “Ответ API” appears only when the API reports the level. Pending selections apply after work and queued messages finish. ChatGPT sign-in hides ∞ because the service rejects `clock`.

For GPT-6.3 Astra on the direct OpenAI Responses API with an API key, **∞** enables [Persistent reasoning](https://developers.openai.com/api/docs/guides/persistent-reasoning) in this web chat. Click **∞** again or use the reset arrow to return to your previous effort. The API allows up to 24 hours per turn and token usage may increase. Studio does not run a local timer.

<details>
<summary>Start screen and appearance</summary>

![New chat with project picker and composer](docs/studio-start.png)

Open **Settings → Appearance → Freehand Studio** to choose Graphite, Glacier or Dusk. Each palette follows your light, dark or system theme. **Snowflakes** adds gently falling snow over a solid background. The snow stays still if you prefer reduced motion in your system settings. **Auto** runs from December 1 through January 14; choose **On** or **Off** to override it. The web UI extension targets Freehand 0.1.5. Restart the profile’s web server after updating, once active tasks finish.

</details>

<details>
<summary>Features and profile isolation</summary>

- **Separate account and browser settings per slot:**
  - Separate `FREEHAND_HOME` (`~/.freehand-1`, `~/.freehand-2`, …, `~/.freehand-N`, mode `0700`) with `auth.json` (`0600`).
  - Separate `CODEX_HOME` (`~/.freehand-N/codex`, mode `0700`, `cli_auth_credentials_store = "file"`) for isolated per-account rate-limit checks.
  - Separate Chromium browser profiles (`Freehand-1`, `Freehand-2`, …, `Freehand-N`) sharing **one** lightweight browser process inside a dedicated `--user-data-dir` (does not touch your personal Chrome/Edge/Brave profile).
- **Dynamic slot scaling & pagination:**
  - Starts with **10 slots** by default.
  - Scale up or down anytime right inside the console manager (`+` adds 5 slots, `+N` adds `N`, `S 25` sets exact total, up to 500) with automatic pagination (`<` / `>` or arrow keys).
- **Non-blocking 5-hour & weekly rate limits:**
  - Displays live quota remaining (`5ч` / `Нед`) and time until reset next to each account, using the same official `codex app-server` (`account/rateLimits/read`) mechanism that Microsoft Freehand uses in `freehand/limits.py`.
  - `fh-menu` shows cached values (`~`) and requests fresh limits every time you open it. Only while the menu is open, it checks again every 60 seconds. Press `T` to pause/resume, `R` to refresh on demand. `-NoAutoRefresh` skips the timer but still checks on open.
  - Each meter shows **remaining** percent and a reset countdown to its right. Yellow means 25% or less, red 5% or less, gray cached. Other window lengths use their own labels instead of the two meters.
  - At most two linked slots are checked concurrently, with no overlapping menu batches. On larger installations each periodic batch selects up to 20 of the oldest entries. Faults and service throttling trigger longer retry intervals.
  - The manager retries a connection failure, timeout or temporary service outage once. If that still fails, the last confirmed reading (under one hour old) appears in gray with its age and reason, e.g. `~сеть 2м`. This is not a current quota. Access and login errors replace the meter instead. After a `429`, menu requests for that slot pause for five minutes, even with `R`.
  - A plan change (such as `PLUS→FREE`) is not proof of subscription expiry. Expiry or account restrictions are shown only on explicit provider signals; sign-in, permission and network errors are separate.
  - Warns immediately (`[!] другая почта`) if a slot's rate-limit login belongs to a different email than its Freehand login.
- **RAM-friendly by design:**
  - **Smart mode (default):** opens only the lightweight Freehand UI for already signed-in slots (skipping the heavy `chatgpt.com` tab to save ~200+ MB RAM per open account), while still opening `chatgpt.com` + `Freehand` for empty/new slots.
  - Switch anytime (`M`) between **Smart**, **Chrome + Freehand (both tabs)**, and **Chrome only (`chatgpt.com`, zero WSL/Freehand RAM)**.
  - Stop a single slot (`X3`) or all servers (`X`) directly from the manager; rate-limit fetcher caps concurrency to 2 workers and exits immediately (`0` lingering `codex` processes).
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

In `Shared` and `Agents`, the web UI streams history from the journal and keeps only the latest full cross-profile snapshot for reconnection. If the event gap is too old, Freehand reloads the conversation from disk. This does **not** shorten saved chats or model context. Web launchers set conservative glibc allocation defaults unless you have supplied your own. No extra background service or changes to `.wslconfig`.

**Optional for Google Chrome:** add `-ChromeMemorySaver` to your usual `install.ps1` command, keeping the same `-DataDir` on updates. Studio or the menu will try to set balanced Memory Saver once, when FH Menu's browser is closed and its Chrome data directory has been initialized. For a new installation, open a profile once, close all FH Menu windows, then open it again. Existing performance preferences and your personal browser are left alone. Chrome may reload inactive tabs. Review or change the setting in `chrome://settings/performance` inside FH Menu's Chrome.

## Freehand Studio and Quick Start

Studio uses Russian labels. Both interfaces use the same profiles and settings.

- Studio starts in **dark mode**. Select **⚙ → Тема** to switch to light mode. Your choice is saved.
- **Double-click** a row to open a profile. Use **⋯** to stop its server or connect quotas after signing in to Freehand. **В фоне** means the window is closed but the server is running.
- **Все профили ▾** filters the list. Search by number or email with `Ctrl+F`. **+** opens the first empty profile. If none are free, Studio asks before adding one (up to 500).
- **↻** or `F5` refreshes quotas. While the icon spins, repeated presses do not start another check. Connected profiles hide the link action; a separate sign-in action is available only after an explicit sign-out.
- Account notices replace the meters. A ban or expired subscription requires an explicit service response. After temporary failures, hover over the gray meters marked **Сбой** for the reason and age of the last successful reading.
- **⚙ Настройки** contains launch modes, automatic refresh, profile count, batch actions and the terminal shortcut. Enter `G` in the console to open Studio.

**Quick Start**, `Enter`, `N` and `fh-next` select the next signed-in, available profile with fresh data and **strictly more than 10%** in each available 5h and weekly window. Open or launching windows, errors, mismatched emails, stale and unknown limits are skipped. Wait for a running quota check or cancel the pending selection with Esc. Enter a slot number or double-click a row to choose manually.

![Studio warnings for connection errors, access denial, account bans and expired subscriptions (synthetic data)](studio-status.png)

### Clear one profile for a different account

1. Let work in that profile finish. Close **FH Menu browser windows** because Chromium keeps the profile index in memory. Leave Studio and your personal browser open.
2. If that slot has an active server, use **⋯ → Остановить сервер** on that row only. Wait for any quota check to finish.
3. Choose **⋯ → Очистить профиль…**. Check the slot number and email, then confirm. Double-click the same row to sign in again.

**Permanent local deletion:** this removes that slot’s Freehand and Codex data, keys, settings, private chats, helper data and browser profile, including saved passwords, cookies, history and bookmarks. Export anything you need first. The provider account, subscription and other slots are not deleted. **In Shared mode the shared chats remain visible to the next account.**

### Sound, context and recovery

- Studio distinguishes loading, a failed profile lookup (retry with F5), and a search with no matches.
- Hover a message or focus its controls with Tab to reveal the time and actions. The space is reserved so the chat stays in place.
- **Shared** profiles share read receipts in `~/.freehand-shared/seen.sqlite3`, separate from chat history. To import older read marks, reopen the updated UI in the profile where you read the chat. Agents and Isolated remain private.
- When **ChatGPT plan** reports quota windows, the web chat requests fresh limits every 30 seconds without hovering. Sleeping tabs may be delayed. Without quota data there is no background polling.
- The header ring opens **last request** usage, model window and estimated remaining tokens. A dash means no estimate yet. Input may shrink when a long conversation is passed to the model in condensed form. In Shared mode reopen the same chat, not a new one with a similar title.
- The speaker toggles notifications for the open chat. Its arrow opens volume and helper notifications independently of context. Defaults are 80% volume and helper notifications off. Saved preferences take precedence. Browser audio needs an initial interaction on the page. Manual stops are silent.
- Hover over the dedicated agents button for up to four jobs in the current chat, active first. Workspace overview shows job counts by status. The drawer shows model and effort; “настройка” identifies an unconfirmed setting rather than a request parameter. Select a job for the report or expand its token count for statistics. Only the launching profile can stop a job.
- With an empty composer, **Продолжить безопасно** appears after a failed or usage-limited turn. It sends a new message asking the model to verify work before continuing, not an automatic replay of the prior command. It cannot roll back side effects; verify important actions yourself.

### Per-chat Auto routing

Open a shared web chat, select **Авто** next to the model, check the reserve profiles, order them with ↑ ↓ and press **Включить авто**. This is off by default and requires direct ChatGPT sign-in via OpenAI Responses. Each chat has its own queue. Different chats can use the same profile concurrently. Studio and terminal Quick Start are unchanged.

The primary profile is separate. Checkboxes and arrows only change reserves. In the default priority mode unmetered profiles follow ready profiles. Manual order works for any row, even while waiting. When the window and request differ, **Окно #4 · API #3** means the current request uses profile 3’s credentials; **Далее #3** indicates the next planned profile. Window 3 need not be open. Chrome storage is separate, but the selected account receives the shared conversation context.

**Приоритет** defaults to eligible profiles with a full five-hour balance, followed by the nearest five-hour reset and then unmetered profiles. Click a period or **Сброс** to change the sort, or use the arrows for manual order. The selected mode persists. Older queues without a saved mode use **Приоритет**.

**Резерв** excludes profiles with 5% or less over five hours or less than 4% weekly. **Ждут сброса** lists these separately, by the reset of the blocking window (the later of the two when both are insufficient). The expected date alone does not establish eligibility.

| Condition | What happens |
|---|---|
| Reserve: below 4% weekly or at most 5% over 5h | Skip this profile when switching. |
| Current: 10% or less over 5h or 2% or less weekly | Select a reserve in the background. Keep the current chat in its original tab; no new window or browser login. |
| 5% or less over 5h or 1% or less weekly | Route subsequent calls from the main agent and helpers to the reserve. |
| Quota updates lost after reserve selection | Switch without waiting for the threshold. |
| Unknown or delayed meter | An explicit quota-exhaustion response can advance to the next selected profile. |

**Все** selects all connected reserves, including those waiting for reset. Cyclic mode also checks those reserves while another profile is working. Verified renewals re-enter the pool without manual selection. **Сброс** sorts by the closest reset for that period. Confirm the red **Выключить авто** button to clear the queue and stop waiting. With Auto off each agent uses its original server account. Account pinning has been removed.

The open Auto dialog reads local cache every 10 seconds and listens for chat state changes. It never polls the provider itself. Active and prepared meters update independently, respecting provider backoff. A meter is optional. Temporary failures keep the checkbox selected. Never substitute a different identity when a slot is reused.

A single pass ends with the queue. **Ждать сброса** starts the next pass 5 or 10 minutes after exhaustion. Metered profiles need a fresh available reading. For selected unmetered accounts, try the actual pending task in the next round, never before a provider-supplied reset time. This sends context and can incur usage; there are no synthetic model probes. An explicit quota rejection can advance to the next authorized profile without another five-minute pause when safe. Sign in again to restore an expired login.

With **Ждать сброса** enabled, a temporary HTTP 403 before output pauses the chat and helpers for five minutes. An ordinary 429 without a quota code, HTTP 500 or a service overload uses the selected 5/10 minute interval. Later provider deadlines take precedence. One real pending request retries on the same account first. Explicit access restrictions, partial output on these failures and uncertain tool actions are not automatically retried.

**Проверить сейчас** runs one pass over the saved queue while waiting. The server allows one manual check per minute per chat across all windows. Provider reset deadlines still apply.

No fixed cycle count applies to a live turn. Stop cancels the turn; disabling Auto ends the wait. Keep the original server running. Agent start times are shown in the preview, drawer and report; hover for the date and seconds.

**Keep the original server running.** Each agent saves a local recovery point at `.state/fh-handoff.json` on handoff. Public text interrupted by an explicit quota failure can be continued, but ambiguous tool events are not automatically replayed. Data never sent by the service cannot be recovered. Select authorized accounts only: each may receive the working context and incur usage.

**Another window.** **Настроить авто** opens settings without changing accounts. Type a plain-text follow-up and choose **После ответа** to send it once after the current turn succeeds, using the active routing settings. Keep the tab open. An error or stop leaves the text in the draft.

### Model and reasoning effort

- On the same service, a shared chat remembers model, effort and Persistent across profiles and restarts. Hover previews; click or release the slider to save without sending a message. During a response the change waits until the entire turn finishes. A normal effort selection can also become the default for new chats on the current profile's matching connection.
- **Агенты → Модель** chooses the model for new helpers in this chat only. With direct ChatGPT sign-in, the picker queries OpenAI for the selected profile. The report distinguishes requested model, sent effort and API-reported model ID when provided. The latter is a provider label, not independent verification.
- Running helpers retain their settings. New helpers normally inherit the active regular effort if their model supports it, not Persistent. Use `fh-agent models` and `fh-agent start review 'Review changes' --model MODEL_ID --effort high` for a one-off choice. From another profile use `fh-agent list --shared` and `fh-agent result --slot 2 review`.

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
- Hover over the branch icon in the upper right for a quick view. Click the icon to inspect tasks, public steps, model, effort, duration, calls, token counts and results. Only the launching profile can stop its own active helpers. The panel labels are in Russian.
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
| `A` | Load all configured slots sequentially (with a 3s pause between windows) |
| `L` / `L1`..`LN` | Link 5h/weekly rate limits for the next signed-in slot or slot `N` (one-time 1-click OAuth in that slot's browser profile) |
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
- `fh-slot <N> <web|cli|login|limits|browser>` — run any slot `1..500` directly
- `fh1`..`fh10`, `fh1-login`..`fh10-login`, `fh1-limits`..`fh10-limits`, `fh1-browser`..`fh10-browser`, `fh1-cli`..`fh10-cli` — quick aliases for slots 1–10

## First-Time Account Setup (Once per Slot)

1. Open an empty slot (`E` or `1`).
2. Sign into ChatGPT Account #1 in the `chatgpt.com` tab.
3. Switch to the **Freehand** tab in the **same** browser window → click **ChatGPT → Sign in with ChatGPT** and approve.
4. *(Optional, for live 5h/weekly limits)* In the manager press **`L1`** (or **`L`**) and approve the 1-click OAuth prompt in that same browser window.
5. Repeat for additional accounts in slots `2`, `3`, … — **1 browser profile window = 1 ChatGPT account**.

> **WSL paths note:** Because Freehand runs inside WSL2 Linux, Windows paths like `C:\Users\Name\project` are accessed as `/mnt/c/Users/Name/project` (or `/mnt/d/...`). For general chats, choose **Conversation (Its own folder)** in Freehand.

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```
By default, your saved accounts (`~/.freehand-*`) and browser profiles (`browsers/`) are preserved. Pass `-RemoveData` to also remove the Windows `browsers/` folder and `config.json`.

## Security & Privacy

See [SECURITY.md](SECURITY.md). In brief:
- Credentials live only on your machine (`~/.freehand-N/auth.json` and `~/.freehand-N/codex/auth.json`, mode `0600`, inside `0700` dirs).
- Local Freehand servers listen exclusively on `127.0.0.1` and never save `?token=` URLs to disk.
- Browser profile isolation separates cookies and sessions only — it does **not** change your IP address or bypass provider policies or workspace restrictions (`3p_login_workspace_scope_denied`).

## License

[MIT](LICENSE)
