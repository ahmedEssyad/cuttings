# Post & Page Screenshots

[Documentation Homepage](index.md) | [GitHub Repository](https://github.com/ahmedEssyad/cuttings)

`cuttings-capture` saves screenshots of **posts** on X (Twitter), Facebook, Instagram, Reddit, LinkedIn, Threads,
Bluesky, Mastodon and TikTok, or of **any web page**. By default only the post itself is captured, cropped
from the page without the site's menus and sidebars.

## Usage

```bash
# one or more posts
cuttings-capture "https://x.com/nvidia/status/2125030292440191362" "https://www.reddit.com/r/nvidia/comments/1y3j4r4/..."

# links from a file (one per line, lines starting with # are ignored)
cuttings-capture -f links.txt

# the whole page instead of only the post
cuttings-capture "https://www.bbc.com/news" --full_page --accept_cookies

# any site: capture the part matching a CSS selector
cuttings-capture "https://example.com/article" --selector "main article"

# a specific post on a profile, not the latest one: by its words and/or its day, in dark mode
cuttings-capture "https://x.com/aplusk" --contains "Kind of cool when that works out" --theme dark
cuttings-capture "https://x.com/aplusk" --post_date 2026-11-19
```

On a profile or feed, `--contains` and `--post_date` scroll down until the post appears. Dates count whether
the site writes them in a `<time>` element or as text ("19 Nov", "Nov 19, 2026"); X shows them as text to
logged-out visitors. Posts cut short with "Show more" are checked, and captured, on their own page, where
the whole text is shown. When no post matches, nothing is saved (status `not_found`): logged out, X only shows
a few recent posts of a profile, so older ones need a login (see below). `--theme dark|light` asks sites
that follow the system setting for that look.

Screenshots are saved to `downloads/screenshots/` as `1.<site> - <page title>.png`, numbered after the
files already there. `screenshots.json` lists every link with its `status` (`saved`, `blocked`,
`login_required`, `failed`) and file.

## Logging in

Many posts are only shown to logged-in visitors. Facebook and Instagram cover the page with a login box;
the tool recognises that and reports `login_required` instead of saving a picture of the login box.
To capture posts you can see with your account:

```bash
# once: a Chrome window opens; log in to the site in it, then close it
cuttings-capture "https://www.facebook.com/" --show_browser --chrome_profile ~/.cuttings/chrome-profile --wait 300

# from then on, use the same profile
cuttings-capture "https://www.facebook.com/NVIDIA/posts/..." --chrome_profile ~/.cuttings/chrome-profile
```

The tool does not get around logins or paywalls, and it only captures the links you give it.

## Arguments

| Argument | Short | Description |
|----------|-------|-------------|
| `urls` |  | Links of the posts or pages. |
| `urls_file` | `f` | Text file with one link per line. |
| `output_directory` | `o` | Folder for the screenshots. Defaults to `downloads/screenshots`. |
| `full_page` | `fp` | Capture the whole page instead of only the post. |
| `contains` | `ct` | On a profile or feed: the post containing these words. |
| `post_date` | `pdt` | On a profile or feed: the post from this day (`YYYY-MM-DD`). |
| `theme` | `th` | `light` or `dark`: the look asked from the site. |
| `selector` | `s` | CSS selector of the part to capture; overrides the built-in post finder. |
| `padding` | `pd` | Space around the post in pixels. Defaults to 16. |
| `width` | `wd` | Browser width in pixels. Defaults to 1000. |
| `max_height` | `mh` | Full-page screenshots longer than this are cut. Defaults to 20000. |
| `wait` | `wt` | Seconds to wait for the post to appear. Defaults to 15. If it does not appear, the whole page is saved with a hint. |
| `page_timeout` | `pt` | Seconds to wait for a page to load. Defaults to 30. |
| `accept_cookies` | `ac` | Click "Accept" on cookie/consent banners first. |
| `language` | `la` | Ask sites for pages in this language (code or name: `fr`, `French`, `ar`, ...). |
| `show_browser` | `sb` | Use a visible Chrome window (needed to log in). |
| `chrome_profile` | `cp` | Chrome profile folder kept between runs, so you stay logged in. |
| `proxy` | `px` | Proxy, e.g. `127.0.0.1:8080`. |
| `chromedriver` | `cd` | Path to chromedriver. Normally not needed. |
| `silent_mode` | `sil` | Prints less output. |

## Notes

- Sites change their pages now and then. If the post is not found any more, the whole page is saved and
  `--selector` lets you point at the post yourself.
- Pages that return an HTTP error (404, 403, 429, 5xx) or a bot check are reported and not saved.
- Exit codes: `0` screenshots were saved (some may have failed), `1` the tool could not run, `2` invalid
  arguments, `3` nothing was saved.
- Posts and pages belong to their authors. Screenshots are for your own reference.
