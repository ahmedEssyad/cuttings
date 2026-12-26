# Contributing

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest ruff
.venv/bin/pytest -q tests --ignore=tests/search/test_live_image_search.py
.venv/bin/ruff check --select F --ignore F841 cuttings tests benchmarks
```

The tests use no network: Chrome, Google and the sites are faked. The ignored file searches the live Google.
`CUTTINGS_BROWSER_TESTS=1` also runs the page scripts in a real Chrome.

The rules of the code are in [docs/architecture.md](docs/architecture.md). In short:

- It works for any subject. Nothing about one story, country or outlet is built in.
- It is for research: finding, checking and sourcing. Editing is another tool.
- It never says something worked when it did not.
- CAPTCHAs, paywalls and sign-ins are left to the user, and requests stay slow.
- No file over 300 lines. New behaviour comes with a test and a line in the docs.

For a site that stopped working, the most useful report has the exact call, the reply and the date.
