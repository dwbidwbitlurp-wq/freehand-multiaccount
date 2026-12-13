# Security Model & Best Practices

## Local Isolation
- Each account slot `N` stores its Freehand state in `~/.freehand-<N>` (directory mode `0700`) and credentials in `~/.freehand-<N>/auth.json` (file mode `0600`).
- Optional rate-limit reading via the official OpenAI Codex CLI stores its credentials separately in `~/.freehand-<N>/codex/auth.json` (`0600`) with `cli_auth_credentials_store = "file"` so accounts never share a system keyring.
- Browser profiles (`Freehand-1`, `Freehand-2`, ...) live inside a dedicated Chromium `--user-data-dir` separate from your personal browser profile, isolating cookies, `localStorage`, and ChatGPT web sessions between slots.

## Network & Token Handling
- Every `freehand web` instance binds exclusively to `127.0.0.1` on an ephemeral localhost port and requires a random per-launch bearer token.
- Session URLs containing `?token=...` are never persisted to disk by this manager.
- Rate-limit caches (`limits-cache.json`, mode `0600`) store only quota percentages, reset timestamps, plan name, and email — never OAuth access/refresh tokens.
- Background `codex app-server` processes are strictly bounded (max 2 concurrent workers, 12-second timeout) and terminated immediately after reading limits.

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
