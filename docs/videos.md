# Video Search & Download

[Documentation Homepage](index.md) | [GitHub Repository](https://github.com/ahmedEssyad/cuttings)

`cuttings-videos` searches the **Videos** tab of Google and downloads the videos it finds
(YouTube, Vimeo, news sites and other sites supported by [yt-dlp](https://github.com/yt-dlp/yt-dlp)).

## Installation

Searching works with the normal installation. Downloading videos needs the optional `yt-dlp` package:

```bash
pip install cuttings
```

For the best quality, also install [ffmpeg](https://ffmpeg.org/download.html)
(`brew install ffmpeg`, `apt-get install ffmpeg`, or the Windows build). YouTube serves video and audio
as separate streams and ffmpeg joins them. Without ffmpeg, only files that already contain both are used,
which usually means a lower resolution.

## Usage

```bash
# download 5 videos
cuttings-videos -k "jensen huang keynote" -l 5

# only list the links (title, link, site, duration) without downloading
cuttings-videos -k "jensen huang keynote" -l 20 --links_only

# short videos and reels (YouTube Shorts, TikTok, Instagram Reels, Facebook Reels, ...)
cuttings-videos -k "jensen huang" -l 10 --short

# short videos uploaded in the past week, at most 360p
cuttings-videos -k "nvidia" -l 3 --duration short --time past-7-days --max_height 360

# several keywords, in a visible Chrome window with a saved profile
cuttings-videos -k "cats, dogs" -l 3 --show_browser --chrome_profile ~/.cuttings/chrome-profile
```

Videos are saved to `downloads/<keyword>/` as `1.<title> [<id>].mp4`, `2.<title> [<id>].mp4`, ...
Every run also writes `downloads/<keyword>/videos.json` with the title, link, site, duration and
saved file of each result.

From Python:

```python
from cuttings.search.videos.client import VideoSearch

videos = VideoSearch()
paths, errors = videos.download({"keywords": "jensen huang keynote", "limit": 3, "max_height": 720})
```

## Arguments

| Argument | Short | Description |
|----------|-------|-------------|
| `keywords` | `k` | Comma separated search keywords. Required. |
| `limit` | `l` | Number of videos per keyword. Defaults to 10. |
| `output_directory` | `o` | Main download folder. Defaults to `downloads`. |
| `short` | `sh` | Search Google's **Short videos** tab instead of the Videos tab: YouTube Shorts, TikTok, Instagram Reels, Facebook Reels, LinkedIn videos and short clips on news sites. |
| `duration` | `du` | Video length. **Values:** `short` (under 4 minutes), `medium` (4-20 minutes), `long` (over 20 minutes) |
| `time` | `w` | Upload time. **Values:** `past-hour`, `past-24-hours`, `past-7-days`, `past-month`, `past-year` |
| `safe_search` | `sa` | Turns on Google SafeSearch. |
| `language` | `la` | Language of the results (code or name: `fr`, `French`, `ar`, ...). See [Languages & Countries](languages.md). |
| `country` | `cn` | Show results as seen from this country (two-letter code: `US`, `FR`, `MR`, ...). |
| `links_only` | `lo` | Only print and save the links to `videos.json`, do not download. |
| `max_height` | `mh` | Highest resolution to download, e.g. `360`, `720`, `1080`. Defaults to 720. Measured on the shorter side, so `360` gives 640x360 for a normal video and 360x640 for a vertical short. Sites that have nothing that small (Facebook, Instagram) give their smallest version. |
| `delay` | `d` | Seconds to wait between two video downloads. |
| `show_browser` | `sb` | Uses a visible Chrome window. If Google shows a CAPTCHA, solve it in the window and the search continues. |
| `chrome_profile` | `cp` | Chrome profile folder kept between runs, so cookies and a solved CAPTCHA are remembered. |
| `captcha_timeout` | `cto` | Seconds to wait for a CAPTCHA to be solved. Defaults to 300. |
| `proxy` | `px` | Proxy for the search and the video downloads. Format: `IP:Port`, `http://IP:Port` or `socks5://IP:Port`. |
| `chromedriver` | `cd` | Path to chromedriver. Normally not needed. |
| `silent_mode` | `sil` | Prints less output. |

## Short videos

With `--short`, Google's Short videos tab is searched. Its cards come from many sites; for some (Instagram,
Facebook, LinkedIn, news sites) Google only gives a redirect link. The tool gets the real address with one
quick request when Google allows it, otherwise in Chrome after Google's waiting page, which gets longer with
each link. When downloading, every delay is waited out (yt-dlp needs the real address); with `--links_only`
Google's links are kept once Google slows down a lot. `videos.json` also lists the `channel` (for example the
account that posted a reel).

Files are named after Google's title of the video (sites' own titles can be "1.8K views · 92 reactions | ..."),
followed by the video's id.

## Notes

- Several keywords are searched in the same Chrome window, one after the other.
- Exit codes: `0` videos were downloaded (some may have failed), `1` the tool could not run, `2` invalid
  arguments, `3` nothing was found or downloaded.
- Long videos are large: a 1.5 hour keynote at 720p is around 1 GB. Use `--duration`, `--max_height`
  or `--links_only` to keep downloads small.
- Videos that are private, age-restricted, members-only or protected by DRM cannot be downloaded and are
  reported as errors; the run continues with the next video.
- Videos are copyrighted by their creators. Only download what you are allowed to, and do not
  re-upload or redistribute videos without permission.
