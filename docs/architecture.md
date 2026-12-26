# Architecture

How the code is organised, and the rules that keep it that way.

## Packages

```
cuttings/
├── search/        Google's search tabs, as libraries and commands
│   ├── images/    cuttings-images: the original image tool (client + mixins, settings, cli)
│   ├── videos/    cuttings-videos: Videos and Short videos, downloads with yt-dlp
│   ├── news/      cuttings-news: News results, full-page captures of the articles
│   ├── google_params.py   language, country and the Chrome identity sent to Google
│   └── google_links.py    Google's redirect links and the real address behind them
├── browser/       Chrome: profiles shared by sessions, the egress guard, the Google lane and its browser
├── capture/       page captures, cookie banners, blocked pages, clean crops, headlines
│   └── posts/     cuttings-capture: posts on X, Facebook, Instagram, Reddit... and any page
├── media/         whisper transcripts, framing, faces and text, overlays, quality, credits, blurring
├── research/      claims and their figures, evidence in pictures, story tools, facts, Wikidata, stocks
└── mcp_server/    the MCP server (cuttings)
    ├── app.py     the server object and the wrapper every tool is registered through
    ├── state.py   the session of this process (sessions.Session + its mixins)
    ├── tools/     the tools, one module per group; importing the package registers them
    ├── saving/    saving pictures and videos into a project
    └── *.py       services the tools share: links, searches, jobs, transcripts, checks, profiles...
```

Dependencies point one way: `mcp_server` uses everything below it; `research` uses `media`; `capture` and
`search` use each other only because the commands share one Chrome, which the image client starts, and the
news tool captures the pages it finds. Nothing below `mcp_server` imports it.

## Rules

- **No file over 300 lines.** `tests/test_layout.py` checks every Python file of the package, the tests and
  the benchmarks. A module that grows past it is split by concern, not by cutting it in half.
- **Modules are imported, not names.** `from cuttings.research import claim_checks`, then
  `claim_checks.check_text(...)`. Code then reads with its origin, import cycles cannot break at import
  time (a name is only looked up when the code runs), and a test that patches `module.name` patches it for
  every caller.
- **Absolute imports** everywhere (PEP 8).
- **Tools are thin.** A module in `mcp_server/tools/` holds the MCP tools of one group and what only they
  use; anything two tools share is a service module next to `tools/`. Services never import tools at
  import time.
- **Large classes are split into mixins by concern.** `ImageSearch` (search page, search URLs,
  files, result pages) and the MCP `Session` (project, Chrome, Google) keep one public class each.
- **Public names have no underscore**; a leading underscore means "used only inside this module".
- **Nothing runs at import** except constants, and the one `Session` in `mcp_server/state.py`.

## Adding an MCP tool

1. Put it in the `mcp_server/tools/` module of its group (or a new module, listed in `tools/__init__.py`).
2. Decorate it with `@app.server.tool(structured_output=False)`; the wrapper adds the `project` argument,
   runs it in the project asked for, and turns unexpected errors into messages that say why.
3. Shared logic goes in a service module, with its tests in `tests/mcp_server/` (no network: Chrome, Google
   and sites are faked; see `tests/support.py`).

## Tests

`tests/` mirrors the packages (`tests/search`, `tests/browser`, `tests/capture`, `tests/media`,
`tests/research`, `tests/mcp_server`). `pytest -q tests --ignore=tests/search/test_live_image_search.py`
runs everything offline; the ignored file makes real Google searches. Browser tests that need a real
Chrome run with `CUTTINGS_BROWSER_TESTS=1`.
