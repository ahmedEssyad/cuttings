# Cuttings

A research desk for Claude, as an MCP server (`cuttings`) and four commands: a script, article or subject in; checked
pictures, videos and reporting with their sources and rights out. Layout and rules: docs/architecture.md.

## Rules
- No Python file over 300 lines (tests/test_layout.py); split by concern
- Import modules, not names, with absolute imports: `from cuttings.research import claim_checks`, then
  `claim_checks.check_text(...)` (tests patch `module.name`)
- Tools stay thin in `cuttings/mcp_server/tools/`; shared logic goes in a service module; services never import tools at
  import time; nothing runs at import except constants and the session in `mcp_server/state.py`
- Public names have no underscore; `_name` is used only inside its module
- Build for any subject and any kind of video or article, driven by the project's profile
- Research, not editing
- CAPTCHAs and paywalls are left to the user; keep Google traffic calm (one lane per computer)
- The do-not-show list is names in text only; no face recognition
- Update the docs with every feature; say clearly what failed and why

## Testing
- `pytest -q tests --ignore=tests/search/test_live_image_search.py` (the ignored file searches the live Google)
- `ruff check --select F --ignore F841 cuttings tests benchmarks`
- No network in tests; shared helpers in tests/support.py; real Chrome with `CUTTINGS_BROWSER_TESTS=1`
- Live checks on copies of projects, never on a user's project folder

## Commits
- One line. No co-author or attribution lines
