# Benchmarks

## Browser modes (`browser_modes.py`)

Compares Chrome window modes for the MCP server - visible, headless (honest and with the original
project's regular-Chrome user agent), minimized and off-screen - on start time, focus, rendering of
three kinds of pages (difference from the visible mode, with a per-page noise floor), the quote
highlight, finding a social post, and Google image searches (stopped at the first CAPTCHA).

```bash
pip install -e ".[mcp]"
python -m benchmarks.browser_modes --out /tmp/bench --reps 3 --google 3
python -m benchmarks.browser_modes --out /tmp/bench --report-only    # rebuild report.md
```

Chrome windows open and close while it runs (about 15-20 minutes). Results depend on the network, the
account and the day; `results/` keeps dated reports to compare.
