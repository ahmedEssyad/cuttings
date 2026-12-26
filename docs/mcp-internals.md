# MCP Server: Settings and Internals

How the [MCP server](mcp.md) is configured and how it works inside. The code layout is in [Architecture](architecture.md).

## Settings

Environment variables, set with `-e NAME=value` in `claude mcp add`:

| Variable | Default | Meaning |
|----------|---------|---------|
| `CUTTINGS_PROJECTS` | `~/video-assets` | Folder holding the projects |
| `CUTTINGS_PROJECT` | the last one used | Project to start in. Without it, a new session (or a reconnect) starts in the project used last (`<projects>/.last_project`, updated by `set_project` and whenever something is saved), else in the project whose manifest or notes changed last, else `default`; `session_status` says which and why |
| `CUTTINGS_BROWSER` | `auto` | `auto`: hidden, with a window when needed (see below); `visible`; `hidden`. (`CUTTINGS_SHOW_BROWSER=1/0` from earlier versions still works) |
| `CUTTINGS_CHROME_PROFILE` | `~/.cuttings/chrome-profile` | Chrome profile kept between sessions (logins, solved CAPTCHAs) |
| `CUTTINGS_BROWSER_IDLE` | `10` | Minutes after which an unused hidden Chrome is closed (it starts again on the next step); `0` = never |
| `CUTTINGS_PARALLEL_VIDEOS` | `4` | Videos downloaded at the same time (1-8) |
| `CUTTINGS_GOOGLE_BROWSER` | on (macOS) | `0`: search Google in each session's own Chrome instead of the Google browser |
| `CUTTINGS_GOOGLE_SPACING` | `5` | Seconds between two Google requests on this computer, all sessions together |
| `CUTTINGS_GOOGLE_PER_HOUR` | `200` | Google requests an hour on this computer, all sessions together |
| `CUTTINGS_GOOGLE_IDLE` | `15` | Minutes after which the unused Google browser closes |
| `CUTTINGS_GOOGLE_HOME` | `~/.cuttings/google` | The Google browser's profile, the lane's state and its log (`log.jsonl`) |
| `CUTTINGS_ACCOUNTS_HOME` | `~/.cuttings/accounts` | One folder per signed-in site (`x/`, `facebook/`): its Chrome profile, lane, log and `account.json` (handle, dates - no cookie values) |
| `CUTTINGS_X_SPACING`, `CUTTINGS_X_PER_HOUR` | `20`, `60` | Seconds between two signed-in X requests, and the hourly cap (all sessions together) |
| `CUTTINGS_FACEBOOK_SPACING`, `CUTTINGS_FACEBOOK_PER_HOUR` | `40`, `60` | The same for Facebook |
| `CUTTINGS_FACEBOOK_STEPS_PER_HOUR` | `300` | Steps inside Facebook's photo viewer (its "next": no page load) an hour, 2 s apart, counted apart from pages |
| `CUTTINGS_TIKTOK_SPACING`, `CUTTINGS_TIKTOK_PER_HOUR` | `20`, `40` | The same for TikTok (read logged out, in its own Chrome) |
| `CUTTINGS_HEALTH_AT_START` | `1` | `0` skips the quick health check when the server starts |
| `CUTTINGS_LANGUAGE` | | Language sites are asked for (e.g. `fr`); searches also take a `language` |
| `CUTTINGS_PROXY` | | Proxy for Chrome and downloads |
| `CUTTINGS_WHISPER_MODEL` | best found | whisper.cpp model for `transcribe`: a path or a name (`small`, `large-v3-turbo`) |
| `CUTTINGS_WHISPER_GPU` | Apple Silicon only | `1`/`0`: use the GPU for whisper.cpp |
| `CUTTINGS_WHISPER_CLI` | `whisper-cli` | The whisper.cpp program, if it is not on the PATH |
| `CUTTINGS_YTDLP_COOKIES` | on | `0`: never retry a refused YouTube download with the cookies of the tool's Chrome |
| `CUTTINGS_FACE_MODEL` | downloaded once | Face detection model (YuNet ONNX) for `crop='auto-face'` |
| `CUTTINGS_ALLOW_PRIVATE` | | `1` allows addresses in private networks (e.g. a local test server); local files never |

## How it works

- **Evidence for each line, not just media.** The research answers, for every asset: what does it show,
  when is it from, which line does it prove, how specific is it, and may we use it. Measured on a real
  project (64 assets, 112 s as a background job): an Intel Arc chip on a GUNNIR card is "related, unsure"
  (GUNNIR is written three times, Intel once), ROG motherboards and Samsung memory are pointed out, Commons
  photos captioned "Intel HQ" are "specific, likely", and the 27 that nothing decides come back as one
  sheet for Claude to look at. `data_pack` on the same story: Intel -28.58% on 30 Oct 2026, the largest
  one-day fall in Yahoo's data - which starts in 1980, so "the worst day in 50 years" needs another source.
  Yahoo's `range=max` answers with 3-month bars; the daily history is asked for with `period1=0`.

- One Chrome is started on the first search and reused for the whole session.
- **Several Claude Code sessions at once.** Chrome lets only one Chrome use a profile folder. When another
  session's Chrome holds the shared profile, this session starts on a copy of it (its logins and cookies at
  that moment, without caches and Chrome's downloadable components, ~10 MB, about 2 s), in `~/.cuttings/session-profiles/<pid>`;
  `session_status` says so. Logins made in the copy stay there and the copy is deleted when the session
  ends. If Chrome still cannot start, the message says why ("the Chrome profile ... is in use by another
  session (Chrome process N)", or Chrome's own reason) instead of a guess.
- **Many items fast.** Measured on a 20 MB/s line (same items, one at a time vs now):

  | | Before | Now |
  |---|---|---|
  | `search_images` of 24 | 16.7 s | 5.7 s |
  | 60 pictures found, shown and saved | 3 searches + downloads (~50 s) | one `search_images(limit=60, save=True)`: 10 s |
  | 20 Commons originals (100-278 MB) | 28-74 s | 18-32 s |
  | 7-8 YouTube videos at 360p | 50-80 s | 19-27 s |
  | `search_videos` | 9.6 s | 4.0 s |

  Where the time went: videos were downloaded one after another, and each YouTube video spends ~5 s
  getting its info before the first byte (one large video already fills the line: 24.5 MB/s), so now 4 run
  at once (`CUTTINGS_PARALLEL_VIDEOS`) and videos sent in pieces (HLS) fetch 4 pieces at a time. Pictures are
  fetched 8 at a time, at most 4 from one site. Each Google page had a fixed 3 s wait, but its results are
  there when it finishes loading, so the wait now ends as soon as the page is ready. Searches fetched twice
  as many pictures as shown and waited for the slowest site; now they stop once enough are in, with one
  retry and 8 s per picture. Asking for more than ~40 pictures scrolled for ~18 s, though scrolling adds no
  new pictures to Google's page. Older manifest entries were fingerprinted again on every download.
  The traffic guard costs ~10% of throughput (20.3 vs 18.3 MB/s) and was not a bottleneck.
- **Chrome does not stay behind.** A hidden Chrome unused for 10 minutes is closed (`CUTTINGS_BROWSER_IDLE`); a
  window stays, since you may be using it. The server closes Chrome and ends when Claude Code stops it
  (SIGTERM, SIGHUP, end of input) and also when the Claude Code process that started it is gone without a
  word (killed or crashed): checked every 30 seconds.
- **Browser mode `auto` (default): hidden until you are needed.** Chrome runs without a window, so it never
  takes your focus. When Google shows a CAPTCHA, a site shows a login box, or a site refuses the hidden
  browser (a bot check, access denied, a post that does not appear), Chrome is started again with a window
  and the same profile (about 2.5 seconds), brought to the front, and the step is tried once more. If you
  still need to act, Claude asks you to do it in that window. Sites that needed the window open in it for
  the rest of the session (Google too, after a CAPTCHA). "Page not found" and server errors do not open a
  window. `browser(action="show")` opens it on purpose, `"hide"` goes back to hidden; logins stay in the profile.
- **Google: one lane and one real browser for the whole computer.** Every Google request of every session
  (searches, every result page inside one, link lookups, the deep health check) waits its turn in one lane:
  at least `CUTTINGS_GOOGLE_SPACING` seconds apart, at most `CUTTINGS_GOOGLE_PER_HOUR` an hour. Google's warning
  signs pause it before a CAPTCHA comes: link lookups made to wait longer than 10 s stop lookups for 15
  minutes and space searches 3x further; "unusual traffic" pauses everything (15 min, doubling). After a
  CAPTCHA nothing is sent - from any session - until the user has solved it in its window, however long
  that takes: the window stays in front on that page, and `browser` leaves it (only
  when its window was closed unsolved does the lane try again, after an hour, then two...). A site's bot
  check in the session's Chrome is kept the same way: no tool opens another page there until it is gone. Every request is written to `log.jsonl`, so the limits can follow what preceded a
  CAPTCHA. On macOS the requests go through the **Google browser**: the user's own Google Chrome app,
  started in the background with its own profile (first a copy of the tool's), hidden by its process id,
  shared by every session (they attach over its debugging port, one at a time), with its own traffic guard
  in a small keeper process that closes it after `CUTTINGS_GOOGLE_IDLE` minutes. Measured: it never takes focus,
  it is a real Chrome (version, OS, graphics card, screen; `navigator.webdriver` false), JavaScript runs at
  full speed while hidden - but a hidden app draws nothing, so screenshots and pages stay in the session's
  Chrome. A CAPTCHA is shown in that same window on the same page: no restart, no second request. Link
  lookups are made inside it like a click, stopped once the destination answers. Before (measured 26 Nov
  2026): headless Chrome said "Windows, Chrome 120" in its user agent and "macOS, Chrome 158" in the client
  hints of the same request, and one search from a fresh profile went straight to a CAPTCHA. The session's
  Chrome now uses the installed Chrome's own user agent, Chrome's own switch for `navigator.webdriver`, and a
  screen larger than its window; image searches no longer send the original project's 2015 page tokens.
- Why this mode: a benchmark (`benchmarks/browser_modes.py`, 3 rounds, 3 kinds of pages) found that hidden
  Chrome renders pages like a visible window and never takes focus, while a visible window takes focus
  every time, a minimized one loads only 12-64% of lazy images, and an off-screen one still takes focus and
  stays partly on screen on macOS. See `benchmarks/results/`.
- Hidden Chrome keeps the original project's user agent (a regular Chrome). X showed its posts to hidden
  Chrome only with it in the benchmark; with or without it, auto mode falls back to the window when a site
  refuses.
- Images shown to Claude are scaled down (a contact sheet of 12 is about 1100x750 pixels, roughly 1,000
  tokens); the files saved in the project keep full quality.
- Video downloads use yt-dlp and can take a while for long videos; `max_height` keeps them small.

## Security

Claude reads web pages through these tools, and a page can contain text written to make it do something
else (prompt injection). The server limits what such text could achieve:

- Only `http` and `https` addresses on the public internet can be opened or downloaded: no local files
  (`file://`), browser pages, `localhost`, private networks or cloud metadata addresses. Addresses are
  checked before opening (for clear messages), and again **when connecting**: all traffic of the server -
  Chrome's pages, iframes, images and scripts, image downloads and yt-dlp - goes through a built-in guard
  proxy that resolves each name once and only connects to public addresses on ports 80, 443, 8080 and 8443.
  That also stops DNS rebinding and private-network content embedded in a public page. Chrome is told not
  to skip the proxy for localhost, and WebRTC may not open routes around it. With `CUTTINGS_PROXY` set to an
  HTTP proxy, the guard sends its checked traffic through it; a SOCKS proxy cannot be chained, and then
  only the check before opening applies (`session_status` says so).
- `view` only shows files inside the projects folder (links pointing outside are refused too).
- Article text, titles and snippets are marked as untrusted web content, and Claude is told to treat them
  as information, not instructions.
- Pictures from the web are only decoded as JPEG, PNG, GIF, WebP, BMP or ICO (Pillow would run
  Ghostscript for EPS/PostScript) and are limited in size and pixels (decompression bombs). Capture areas
  computed by JavaScript inside a page are checked and limited, since a hostile page can tamper with them.
- ffmpeg only reads local files (`-protocol_whitelist file`), only real video containers are accepted (a
  "video" could be a playlist pointing elsewhere), and each run has CPU and memory limits. Videos larger
  than `max_size_mb` (default 2000) are refused before anything is fetched (the size of the formats the
  download would take, picture and sound together), and half-downloaded files of a stopped or failed download
  are removed.
- Background jobs keep the project they started in, at most 10 run or wait at a time, and a stuck page
  cannot block the tools for ever: they wait at most 3 minutes for Chrome, and `browser(action="close")` always
  resets it. Google result pages are spaced a little to make CAPTCHAs less likely.
- Ids carry a tag for each server run (`img-kq3`), so an id from before a restart is refused instead of
  meaning a different picture.
- A damaged `manifest.json` is kept as `manifest.damaged-<time>.json` and never overwritten.
- When Claude Code stops the server, Chrome is closed and the cache of unused images is cleared.

**Logged-in accounts.** The Chrome profile keeps the logins you make in it, and the tools use them. A
malicious page could try to steer Claude to your private pages (messages, settings) and from there into
search queries. Log in only to the accounts the work needs, ideally accounts used just for this, and keep
this profile separate from your everyday browser (it is by default).

## Rights

Images, videos, articles and posts belong to their owners. The manifest keeps every source for attribution,
`usage_rights='labeled-for-reuse'` finds images marked for reuse, and Claude is told to summarize and
paraphrase articles with a citation instead of copying long passages. Check the license of anything you
publish.
