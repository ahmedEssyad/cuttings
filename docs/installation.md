# Installation

You need a Mac or Linux computer, [Google Chrome](https://www.google.com/chrome/) and
[Claude Code](https://claude.com/claude-code).

```bash
curl -LsSf https://raw.githubusercontent.com/ahmedEssyad/cuttings/main/install.sh | sh
```

It installs into `~/.cuttings`, with its own Python, and connects Cuttings to Claude Code. Run it again to update.

Your projects go into `~/cuttings`; for another folder, put `CUTTINGS_PROJECTS=/your/folder` before `sh` the first time.
To read the script before running it: [install.sh](https://github.com/ahmedEssyad/cuttings/blob/main/install.sh).

To remove Cuttings: `claude mcp remove cuttings --scope user`, then delete `~/.cuttings`. Your projects stay.

With your own Python (3.10 or newer) instead, from a copy of the repository:

```bash
python3 -m venv ~/.cuttings/venv
~/.cuttings/venv/bin/pip install .
claude mcp add cuttings --scope user -e CUTTINGS_PROJECTS=$HOME/cuttings -- ~/.cuttings/venv/bin/cuttings
```

Start a new Claude Code session and ask it to run `health_check`: it says what works on your computer.

Optional, for video clips and transcripts (macOS): `brew install ffmpeg whisper-cpp`, and a model as described in
[the MCP page](mcp.md).

Without Claude, the four commands are in `~/.cuttings/venv/bin/`:

```bash
~/.cuttings/venv/bin/cuttings-images --keywords "lighthouse" --limit 1
```

The driver for Chrome is installed by itself.
