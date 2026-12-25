#!/bin/sh
# Installs Freehand, official OpenAI Codex CLI (for rate limits), and multi-account helpers inside WSL2.
set -eu

SKIP_BINARIES="${FH_SKIP_BINARIES:-0}"
SLOT_COUNT="${FH_SLOT_COUNT:-10}"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
CFG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/freehand-multi"

mkdir -p "$BIN_DIR" "$CFG_DIR"
if [ ! -f "$CFG_DIR/config.env" ]; then
    (umask 077; printf 'FH_SLOT_COUNT=%s\n' "$SLOT_COUNT" > "$CFG_DIR/config.env")
fi
chmod 700 "$CFG_DIR"

if [ "$SKIP_BINARIES" != "1" ]; then
    if [ ! -x "$BIN_DIR/freehand" ]; then
        # Match the extension's tested API and frontend assets. Never downgrade a user's installation.
        echo "[WSL] Installing Microsoft Freehand 0.1.5..."
        if [ ! -x "$BIN_DIR/uv" ] && ! command -v uv >/dev/null 2>&1; then
            curl -LsSf https://astral.sh/uv/install.sh | UV_UNMANAGED_INSTALL="$BIN_DIR" sh
        fi
        UV="$BIN_DIR/uv"
        if [ ! -x "$UV" ]; then UV="$(command -v uv)"; fi
        UV_TOOL_BIN_DIR="$BIN_DIR" "$UV" tool install --python 3.12 'freehand-ai==0.1.5'
    else
        echo "[WSL] Freehand already installed."
    fi

    if [ ! -x "$BIN_DIR/codex" ]; then
        echo "[WSL] Installing official OpenAI Codex CLI (for 5h/weekly rate limits)..."
        ARCH="$(uname -m)"
        case "$ARCH" in
            x86_64|amd64) ASSET="codex-x86_64-unknown-linux-musl.tar.gz" ;;
            aarch64|arm64) ASSET="codex-aarch64-unknown-linux-musl.tar.gz" ;;
            *)
                echo "[WSL] Warning: unsupported arch '$ARCH' for prebuilt Codex binary; skipping Codex CLI." >&2
                ASSET=""
                ;;
        esac
        if [ -n "$ASSET" ]; then
            TMPDIR="$(mktemp -d)"
            trap 'rm -rf "$TMPDIR"' EXIT
            curl -fsSL "https://github.com/openai/codex/releases/latest/download/$ASSET" -o "$TMPDIR/codex.tar.gz"
            tar -xzf "$TMPDIR/codex.tar.gz" -C "$TMPDIR"
            FOUND="$(find "$TMPDIR" -maxdepth 2 -type f -name "codex*" ! -name "*.tar.gz" | head -n 1)"
            if [ -n "$FOUND" ]; then
                install -m 0755 "$FOUND" "$BIN_DIR/codex"
                echo "[WSL] Installed: $("$BIN_DIR/codex" --version)"
            fi
        fi
    else
        echo "[WSL] Codex CLI already installed: $("$BIN_DIR/codex" --version 2>/dev/null || echo ok)"
    fi
fi

# Fresh installs include agents and shared chats. Do not mix existing private histories on upgrade.
python3 "$SCRIPT_DIR/install-chat.py" "${FH_CHAT_MODE:-Keep}"

STUDIO_DIR="$HOME/.local/share/fh-studio"
install -d -m 0700 "$STUDIO_DIR"
install -m 0600 "$SCRIPT_DIR/studio.py" "$SCRIPT_DIR/studio.css" "$SCRIPT_DIR/studio.js" "$SCRIPT_DIR/agents/web_language.py" "$STUDIO_DIR/"

echo "[WSL] Installing multi-account helper scripts into $BIN_DIR..."
for name in fh-open-browser fh-slot fh-freehand-web fh-slots-json fh-refresh-limits fh-status fh-stop fh-reset fh-profile fh-usage-stats; do
    tr -d '\r' < "$SCRIPT_DIR/$name" > "$BIN_DIR/$name"
    chmod 0755 "$BIN_DIR/$name"
done

# Create convenient fh1..fh10 wrappers (slots above 10 work automatically via fh-slot <N> and the console manager)
for i in $(seq 1 10); do
    mkdir -p "$HOME/.freehand-$i"
    chmod 700 "$HOME/.freehand-$i"

    cat > "$BIN_DIR/chrome-fh$i" <<EOF
#!/bin/sh
export FH_SLOT="$i"
exec "\$HOME/.local/bin/fh-open-browser" "\$@"
EOF
    chmod 0755 "$BIN_DIR/chrome-fh$i"

    cat > "$BIN_DIR/fh$i" <<EOF
#!/bin/sh
exec "\$HOME/.local/bin/fh-slot" "$i" web "\$@"
EOF
    chmod 0755 "$BIN_DIR/fh$i"

    cat > "$BIN_DIR/fh$i-cli" <<EOF
#!/bin/sh
exec "\$HOME/.local/bin/fh-slot" "$i" cli "\$@"
EOF
    chmod 0755 "$BIN_DIR/fh$i-cli"

    cat > "$BIN_DIR/fh$i-login" <<EOF
#!/bin/sh
exec "\$HOME/.local/bin/fh-slot" "$i" login "\$@"
EOF
    chmod 0755 "$BIN_DIR/fh$i-login"

    cat > "$BIN_DIR/fh$i-limits-login" <<EOF
#!/bin/sh
exec "\$HOME/.local/bin/fh-slot" "$i" limits "\$@"
EOF
    chmod 0755 "$BIN_DIR/fh$i-limits-login"

    cat > "$BIN_DIR/fh$i-browser" <<EOF
#!/bin/sh
exec "\$HOME/.local/bin/fh-slot" "$i" browser "\$@"
EOF
    chmod 0755 "$BIN_DIR/fh$i-browser"
done

# Ensure PATH includes ~/.local/bin in interactive shells
if [ -f "$HOME/.bashrc" ] && ! grep -q '\.local/bin' "$HOME/.bashrc" 2>/dev/null; then
    printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$HOME/.bashrc"
fi

echo "[WSL] Ready (default slots: $SLOT_COUNT)."
