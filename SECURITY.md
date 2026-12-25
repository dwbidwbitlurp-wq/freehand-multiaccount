# Security Model & Best Practices

## Local Isolation
- Each account slot `N` stores its Freehand state in `~/.freehand-<N>` (directory mode `0700`) and credentials in `~/.freehand-<N>/auth.json` (file mode `0600`).
- Optional rate-limit reading via the official OpenAI Codex CLI stores its credentials separately in `~/.freehand-<N>/codex/auth.json` (`0600`) with `cli_auth_credentials_store = "file"` so accounts never share a system keyring.
- Browser profiles (`Freehand-1`, `Freehand-2`, ...) live inside a dedicated Chromium `--user-data-dir` separate from your personal browser profile, isolating cookies, `localStorage`, and ChatGPT web sessions between slots.

## Network & Token Handling
- Every `freehand web` instance binds exclusively to `127.0.0.1` on an ephemeral localhost port and requires a random per-launch bearer token.
- Session URLs containing `?token=...` are never persisted to disk by this manager.
- Rate-limit caches (`limits-cache.json`, mode `0600`) store only quota percentages, reset timestamps, plan name, and email — never OAuth access/refresh tokens.
- Rate limits and supported Codex account usage are read from an already authorized, isolated, matching account. No shared authentication store, transparent OAuth login or unapproved credential forwarding is used. Unavailable provider data is represented as unavailable or stale, not as a fabricated zero or expiry date.
- Background `codex app-server` reads use bounded concurrency and timeouts (up to two workers in a batch); processes are terminated after reading. Temporary failures and rate limits are subject to retry/backoff, not unlimited parallel calls.
- Local profile disablement blocks subsequent managed launches and Auto eligibility; Freehand 0.1.5 also has a runtime guard for new model requests. It is not a general OS-level access control for unrelated clients. It does not sign out, delete, cancel billing, change provider account state, or promise that an already in-flight model call has stopped.

## What Browser Isolation Does NOT Do
- Browser profiles isolate local cookies and storage only; they do **not** mask your IP address, device, or network identity.
- Third-party OAuth access still depends on the ChatGPT subscription and workspace permissions of each account (for example, `3p_login_workspace_scope_denied` indicates a workspace/account restriction, not a cookie issue).
- Remember that Microsoft Freehand itself runs agent bash commands without a sandbox, with your WSL user's permissions. Only work on trusted repositories or use a container/VM for untrusted code.

## Never Share
Never share or commit:
- `~/.freehand-*/auth.json` or `~/.freehand-*/codex/auth.json`
- Local Freehand URLs containing `?token=...`
- Your `browsers/` directory (contains active browser cookies)
- Your local `config.json` / `config.env`
- `~/.config/freehand-multi/auto-defaults.json`, shared-chat Auto state and `~/.local/share/fh-usage-stats/` (private account and usage metadata). The usage database retains pseudonymous account identifiers and previously fetched token statistics after the profile is removed; hashes alone are not guaranteed anonymity. Back up or delete that local analytics history deliberately, separately from the profile itself.

## Shared chat data and subagents

On **fresh installs**, Shared mode exposes the same local conversation tree to all current and future FH Menu slots of that WSL user. Do not mix personal and organizational data, unrelated users or providers unless this is explicitly permitted. Choose `-ChatMode Agents` for independent histories or `-ChatMode Isolated` for the unextended launcher. This is not a sandbox or an OS-level access boundary.

- `~/.freehand-shared/` contains common chat messages, active model context, attachments, tool output, snapshots, traces and migration metadata. A message may itself contain sensitive information. A new turn can send that context to a different provider. No credentials file is imported into this directory.
- `~/.freehand-N/fh-session-settings/` and `~/.freehand-N/fh-workers/` hold local settings and helper data. In Agents mode workers live inside that slot's sessions. Shared mode makes tasks, status, public steps and final reports visible across slots. Treat all these directories as private. Never publish them.
- Imported originals remain in the original slot. Shared deletes go to the deleting profile's trash. Disabling or uninstalling the extension does not erase shared or slot-local data. Back up these directories before changing modes.
- Helpers run as the WSL user with the same project access as the parent. Shared mode serializes model turns in one chat, not simultaneous file changes across different chats or helpers.
- Common Auto settings are opt-in and may apply to all shared chats without their own overrides. A local Off override remains an override. Opting into all available profiles also permits newly created, higher-numbered slots to be enrolled after their first sign-in. Reused slots and changed identities in an already bound slot require explicit reselection. Only select profiles you own or are explicitly authorized to use for those conversations; routed requests can send working context to a different authorized account. Access denials, blocked accounts, provider policy restrictions and uncertain tool side effects are not bypassed by the shared queue.
