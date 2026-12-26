#!/bin/sh
# Installs Cuttings, or updates it, and connects it to Claude Code. No administrator password, and nothing outside
# ~/.cuttings except uv's own cache and Python, and the connection in Claude Code's settings. Run it again to update.
set -eu

HOME_DIR="$HOME/.cuttings"
VENV="$HOME_DIR/venv"
PROJECTS="${CUTTINGS_PROJECTS:-$HOME/cuttings}"
SOURCE="${CUTTINGS_SOURCE:-https://github.com/ahmedEssyad/cuttings/archive/refs/heads/main.zip}"

say() { printf '%s\n' "$*"; }
stop() { printf 'Not installed: %s\n' "$*" >&2; exit 1; }

find_uv() {
    for uv in "$(command -v uv || true)" "$HOME/.local/bin/uv" "$HOME_DIR/bin/uv"; do
        if [ -n "$uv" ] && [ -x "$uv" ]; then UV="$uv"; return 0; fi
    done
    return 1
}

find_claude() {
    for claude in "$(command -v claude || true)" "$HOME/.local/bin/claude" /opt/homebrew/bin/claude /usr/local/bin/claude; do
        if [ -n "$claude" ] && [ -x "$claude" ]; then CLAUDE="$claude"; return 0; fi
    done
    return 1
}

has_chrome() {
    [ -d "/Applications/Google Chrome.app" ] || [ -d "$HOME/Applications/Google Chrome.app" ] ||
        command -v google-chrome >/dev/null 2>&1 || command -v google-chrome-stable >/dev/null 2>&1
}

main() {
    case "$(uname -s)" in
        Darwin | Linux) ;;
        *) stop "Cuttings runs on macOS and Linux." ;;
    esac
    command -v curl >/dev/null 2>&1 || stop "curl is needed."
    mkdir -p "$HOME_DIR"

    if ! find_uv; then
        say "Getting uv, which installs Python packages (into $HOME_DIR/bin)..."
        curl -LsSf https://astral.sh/uv/install.sh -o "$HOME_DIR/uv-install.sh" || stop "uv could not be downloaded."
        UV_UNMANAGED_INSTALL="$HOME_DIR/bin" sh "$HOME_DIR/uv-install.sh" >/dev/null 2>&1 || stop "uv could not be installed."
        rm -f "$HOME_DIR/uv-install.sh"
        find_uv || stop "uv could not be installed."
    fi

    say "Installing Cuttings (a minute or two the first time)..."
    if [ ! -x "$VENV/bin/python" ]; then
        "$UV" venv --quiet --python 3.12 "$VENV" || stop "Python could not be set up."
    fi
    # ready-made packages only: the newest version of some has none for Intel Macs, and compiling needs developer tools
    "$UV" pip install --quiet --python "$VENV/bin/python" --upgrade --refresh-package cuttings \
        --reinstall-package cuttings --only-binary :all: --no-binary cuttings "cuttings @ $SOURCE" || stop "the packages could not be installed."
    [ -x "$VENV/bin/cuttings" ] || stop "the cuttings command is missing."

    connected=no
    if ! find_claude; then
        say "Claude Code was not found. Install it (https://claude.com/claude-code), then run this again."
    elif "$CLAUDE" mcp get cuttings >/dev/null 2>&1; then
        say "Claude Code already knows Cuttings: its settings were left as they are."
        connected=yes
    elif "$CLAUDE" mcp add cuttings --scope user -e "CUTTINGS_PROJECTS=$PROJECTS" -- "$VENV/bin/cuttings" >/dev/null; then
        connected=yes
    else
        say "Claude Code did not accept the connection. Run this again, or see docs/troubleshooting.md."
    fi

    has_chrome || say "Google Chrome is missing, and Cuttings needs it: https://www.google.com/chrome/"
    command -v ffmpeg >/dev/null 2>&1 || say "Optional, for video clips: ffmpeg (on a Mac: brew install ffmpeg)."

    say ""
    say "Cuttings is installed. Projects go into $PROJECTS"
    if [ "$connected" = yes ]; then
        say "Start a new Claude Code session and ask it: run health_check"
    fi
}

main "$@"
