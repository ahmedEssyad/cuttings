# Installation

You need a Mac or Linux computer with Python 3.10 or newer, [Google Chrome](https://www.google.com/chrome/) and
[Claude Code](https://claude.com/claude-code).

```bash
git clone https://github.com/ahmedEssyad/cuttings.git
python3 -m venv ~/.cuttings/venv
~/.cuttings/venv/bin/pip install ./cuttings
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
