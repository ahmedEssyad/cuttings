# News Search & Screenshots

[Documentation Homepage](index.md) | [GitHub Repository](https://github.com/ahmedEssyad/cuttings)

`cuttings-news` searches the **News** tab of Google and saves a **full-page screenshot** (PNG) of
each article, exactly as it looks in Chrome. It needs nothing beyond the normal installation.

## Usage

```bash
# screenshots of the top 10 articles
cuttings-news -k "nvidia"

# newest articles from the past 24 hours
cuttings-news -k "nvidia" -l 5 --time past-24-hours --sort_by_date

# only list the articles (source, headline, age, snippet, link) without screenshots
cuttings-news -k "nvidia, amd" -l 20 --links_only

# dig deeper: everything written about a subject, across many pages and time ranges
cuttings-news -k "nvidia" --deep --links_only

# a visible Chrome window with a saved profile (see "Paywalls and logins" below)
cuttings-news -k "nvidia" --show_browser --chrome_profile ~/.cuttings/chrome-profile
```

Screenshots are saved to `downloads/<keyword>/` as `1.<source> - <headline>.png`, `2.<source> - <headline>.png`, ...
Every run also updates `downloads/<keyword>/news.json` with the headline, source, age, snippet, link and
screenshot file of each article.

Running the same search again into the same folder skips articles already saved there and numbers new
screenshots after the existing ones (`--redownload` saves them again).

From Python:

```python
from cuttings.search.news.client import NewsSearch

news = NewsSearch()
paths, errors = news.download({"keywords": "nvidia", "limit": 5, "time": "past-7-days"})
```

## Arguments

| Argument | Short | Description |
|----------|-------|-------------|
| `keywords` | `k` | Comma separated search keywords. Required. |
| `limit` | `l` | Number of articles per keyword. Defaults to 10 (100 with `--deep`). More than 10 are taken from the next results pages. |
| `output_directory` | `o` | Main download folder. Defaults to `downloads`. |
| `time` | `w` | How recent the articles are. **Values:** `past-hour`, `past-24-hours`, `past-7-days`, `past-month`, `past-year` |
| `sort_by_date` | `sd` | Newest articles first instead of most relevant. |
| `safe_search` | `sa` | Turns on Google SafeSearch. |
| `language` | `la` | Language of the articles; sites are also asked for pages in it when taking screenshots (code or name: `fr`, `French`, `ar`, ...). See [Languages & Countries](languages.md). |
| `country` | `cn` | Show results as seen from this country (two-letter code: `US`, `FR`, `MR`, ...). |
| `deep` | `dp` | Dig deeper: runs six searches (any time, newest first, past 24 hours, past week, past month, past year), follows up to 10 results pages each, and merges them without duplicates, taking turns so recent and older coverage are both included. With `--time`, only that time range is searched (most relevant and newest first). |
| `accept_cookies` | `ac` | Clicks "Accept" on cookie/consent banners (OneTrust, Didomi, Sourcepoint, Quantcast, Cookiebot and similar, also inside consent frames) before taking the screenshot. |
| `links_only` | `lo` | Only print and save the article list to `news.json`, no screenshots. |
| `width` | `wd` | Browser width for the screenshots, in pixels. Defaults to 1280. |
| `max_height` | `mh` | Screenshots of longer pages are cut at this many pixels. Defaults to 20000. |
| `page_timeout` | `pt` | Seconds to wait for an article to load; slower pages are captured as they are. Defaults to 30. |
| `delay` | `d` | Seconds to wait between two articles. |
| `redownload` | `rd` | Save articles again even if this folder already has them. |
| `show_browser` | `sb` | Uses a visible Chrome window. If Google shows a CAPTCHA, solve it in the window and the search continues. |
| `chrome_profile` | `cp` | Chrome profile folder kept between runs (cookies, logins, a solved CAPTCHA). |
| `captcha_timeout` | `cto` | Seconds to wait for a CAPTCHA to be solved. Defaults to 300. |
| `proxy` | `px` | Proxy for the search and the articles. Format: `IP:Port` or `http://IP:Port`. |
| `chromedriver` | `cd` | Path to chromedriver. Normally not needed. |
| `silent_mode` | `sil` | Prints less output. |

## Paywalls and logins

Some news sites show a login wall, paywall or cookie banner over the article. The screenshot then shows that
page, and the tool warns that the screenshot is "only one screen tall". The tool does not get around paywalls.
To capture articles from a site you have an account with, run once with `--show_browser --chrome_profile <folder>`,
log in (or accept the cookie banner) in that Chrome window, and keep using the same `--chrome_profile`.

## What gets saved

`news.json` lists every article with its `status`:

- `saved`: the screenshot is in the folder (`file`).
- `blocked`: not saved because the page was an error or block page: HTTP 404/403/429/5xx, a bot check
  ("Just a moment...", "Verify you are human") or "access denied". These are counted as errors and tried again next run.
- `failed`: the page could not be opened or captured.

`published` is the article's date and time from Google (in UTC, for results in any language).
`resolved` is `false` when Google kept the article's real address behind its waiting page; `link` is then
Google's redirect link, which leads to the article in a browser. If Chrome crashes during a long run it is
started again and the run continues.

## Notes

- Google only reveals the address of some articles after a short waiting page that gets longer with each
  article. When saving screenshots this happens on the way to the article; with `--links_only` it can make
  a long list take a minute.
- Google's News tab no longer supports limiting results to one site (`site:` switches to normal web results),
  so there is no site option.
- Exit codes: `0` screenshots were saved (some may have failed), `1` the tool could not run, `2` invalid
  arguments, `3` nothing was found or saved.
- Articles are copyrighted by their publishers. Screenshots are for your own reference; do not republish them.
