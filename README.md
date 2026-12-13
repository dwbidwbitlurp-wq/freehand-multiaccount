# Freehand Multi-Account Manager (Windows + WSL2)

English | [Русский (README.ru.md)](README.ru.md)

Run multiple independent **ChatGPT** accounts with [Microsoft Freehand](https://github.com/microsoft/FreeHand) on Windows + WSL2 — with isolated browser profiles, dynamic slot scaling (10 slots by default, expandable to any number up to 500), non-blocking live **5-hour & weekly rate limits + reset countdowns**, and low RAM usage.

## Features

- **Full local isolation per account slot:**
  - Separate `FREEHAND_HOME` (`~/.freehand-1`, `~/.freehand-2`, …, `~/.freehand-N`, mode `0700`) with `auth.json` (`0600`).
  - Separate `CODEX_HOME` (`~/.freehand-N/codex`, mode `0700`, `cli_auth_credentials_store = "file"`) for isolated per-account rate-limit checks.
  - Separate Chromium browser profiles (`Freehand-1`, `Freehand-2`, …, `Freehand-N`) sharing **one** lightweight browser process inside a dedicated `--user-data-dir` (does not touch your personal Chrome/Edge/Brave profile).
- **Dynamic slot scaling & pagination:**
  - Starts with **10 slots** by default.
  - Scale up or down anytime right inside the console manager (`+` adds 5 slots, `+N` adds `N`, `S 25` sets exact total, up to 500) with automatic pagination (`<` / `>` or arrow keys).
- **Non-blocking 5-hour & weekly rate limits:**
  - Displays live quota remaining (`5ч` / `Нед`) and time until reset next to each account, using the same official `codex app-server` (`account/rateLimits/read`) mechanism that Microsoft Freehand uses in `freehand/limits.py`.
  - Updates asynchronously in the background with an in-place `[обн. /]` indicator — never blanks the screen or blocks keyboard input.
  - Warns immediately (`[!] другая почта`) if a slot's rate-limit login belongs to a different email than its Freehand login.
- **RAM-friendly by design:**
  - **Smart mode (default):** opens only the lightweight Freehand UI for already signed-in slots (skipping the heavy `chatgpt.com` tab to save ~200+ MB RAM per open account), while still opening `chatgpt.com` + `Freehand` for empty/new slots.
  - Switch anytime (`M`) between **Smart**, **Chrome + Freehand (both tabs)**, and **Chrome only (`chatgpt.com`, zero WSL/Freehand RAM)**.
  - Stop a single slot (`X3`) or all servers (`X`) directly from the manager; rate-limit fetcher caps concurrency to 2 workers and exits immediately (`0` lingering `codex` processes).
  - Background Freehand servers launch without cluttering the Windows taskbar with extra console windows.

## Console Manager Preview

```text
=====================================================================================================
  Freehand + ChatGPT: пульт профилей (лимиты 5ч / Нед и сброс)   |   C:\Users\<User>\Freehand\browsers\chrome
=====================================================================================================
  Режим: Умный (активным только Freehand [экономия RAM]; новым + chatgpt.com)
  Свободно RAM: 4.12 ГБ   |   Слотов: 10   |   обновлено: 16:40:12

  [ 1] account1@example.com                 [ВКЛ]  | [plus] 5ч: ост.100% (4ч 25м) | Нед: ост.84% (6д 1ч)
  [ 2] account2@example.com                 [ВКЛ]  | [plus] 5ч: ост.76% (3ч 12м) | Нед: ост.65% (5д 22ч)
  [ 3] account3@example.com                        | Лимиты: не подкл. (L3)
  [ 4] Пустой слот (новый аккаунт)
  ...
  [10] Пустой слот (новый аккаунт)
```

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
3. Launch the interactive manager via **`Win + R` → `fh-menu`** (or double-click `Freehand-Manager.cmd` in your `DataDir`).

## Daily Usage

### Inside the Console Manager (`fh-menu`)

| Key | Action |
|---|---|
| `1`..`N` | Open a specific slot by number |
| `N` or `Enter` | Load the next configured slot in order (`1 → 2 → 3…`) |
| `E` | Open the next **empty** slot to sign in / register a new account |
| `A` | Load all configured slots sequentially (with a 3s pause between windows) |
| `L` / `L1`..`LN` | Link 5h/weekly rate limits for the next signed-in slot or slot `N` (one-time 1-click OAuth in that slot's browser profile) |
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
