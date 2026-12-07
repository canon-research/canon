#!/bin/sh
# Install Canon Research on macOS or Linux:
#   curl -LsSf https://raw.githubusercontent.com/canon-research/canon/main/scripts/install.sh | sh
# It installs uv (a small, self-contained Python installer) if needed, then the latest Canon release, adds a
# "Canon Research" launcher, and starts the app. Nothing needs admin rights; everything lives in your home folder.
set -e
REPO="canon-research/canon"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }

say "Installing Canon Research…"
if ! command -v uv >/dev/null 2>&1; then
  say "Getting uv (Python installer)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

WHEEL=$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
  | grep -o '"browser_download_url": *"[^"]*\.whl"' | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')
if [ -z "$WHEEL" ]; then echo "Could not find a Canon release to install. Check your internet connection."; exit 1; fi

say "Installing the app (this can take a minute the first time)…"
uv tool install --force --python 3.12 "canon-research[llm] @ $WHEEL"
CANON="$(command -v canon || echo "$HOME/.local/bin/canon")"

case "$(uname -s)" in
  Darwin)
    LAUNCHER="$HOME/Desktop/Canon Research.command"
    printf '#!/bin/sh\n"%s"\n' "$CANON" > "$LAUNCHER" && chmod +x "$LAUNCHER"
    say "Added \"Canon Research\" to your Desktop. Double-click it to start Canon." ;;
  Linux)
    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/canon-research.desktop" <<DESK
[Desktop Entry]
Name=Canon Research
Comment=Citation ledgers and citation universes
Exec=$CANON
Terminal=true
Type=Application
Categories=Education;Science;
DESK
    say "Added Canon Research to your applications menu." ;;
esac

say "Done. Starting Canon Research — it opens in your browser. Keep this window open while you use it."
exec "$CANON"
