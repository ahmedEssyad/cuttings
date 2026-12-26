# Input Arguments

[Documentation Homepage](index.md) | [GitHub Repository](https://github.com/ahmedEssyad/cuttings)

This page provides a complete reference of all arguments/parameters available in cuttings.

## Arguments Reference

| Argument | Short | Description |
|----------|-------|-------------|
| `config_file` | `cf` | Pass arguments via a config file (JSON format). If this argument is present, command line arguments will be discarded. See [config file format](examples.md#config-file-format) for details. |
| `keywords` | `k` | Keywords/key phrases to search for. For multiple keywords, wrap in quotes. **Tips:** Type keyword normally for best match, wrap in double quotes ("") for exact phrase, use OR between words for either/or search, use minus (-) to exclude words. |
| `keywords_from_file` | `kf` | File name to import keywords from. Add one keyword per line. Only `.txt` or `.csv` files allowed. |
| `prefix_keywords` | `pk` | Words added before main keyword. Example: if keyword is 'car' and prefix is 'red,blue', searches 'red car' and 'blue car'. |
| `suffix_keywords` | `sk` | Words added after main keyword. Example: if keyword is 'car' and suffix is 'red,blue', searches 'car red' and 'car blue'. |
| `limit` | `l` | Number of images to download. Defaults to 100 if not specified. |
| `related_images` | `ri` | Downloads images from related keywords shown on Google Images. No value needed, just add the flag. **Note:** Can download hundreds/thousands of additional images. |
| `format` | `f` | Image format/extension. **Values:** `jpg`, `gif`, `png`, `bmp`, `svg`, `webp`, `ico`, `raw` |
| `color` | `co` | Color filter. **Values:** `red`, `orange`, `yellow`, `green`, `teal`, `blue`, `purple`, `pink`, `white`, `gray`, `black`, `brown` |
| `color_type` | `ct` | Color type filter. **Values:** `full-color`, `black-and-white`, `transparent` |
| `usage_rights` | `r` | Usage rights/license filter. **Values:** `labeled-for-reuse-with-modifications`, `labeled-for-reuse`, `labeled-for-noncommercial-reuse-with-modification`, `labeled-for-nocommercial-reuse` |
| `size` | `s` | Relative size of images. **Values:** `large`, `medium`, `icon`, `>400*300`, `>640*480`, `>800*600`, `>1024*768`, `>2MP`, `>4MP`, `>6MP`, `>8MP`, `>10MP`, `>12MP`, `>15MP`, `>20MP`, `>40MP`, `>70MP` |
| `exact_size` | `es` | Exact image resolution. Format: `<width>,<height>` (e.g., `-es 1024,768`). **Note:** Cannot use both `size` and `exact_size` in same query. |
| `aspect_ratio` | `a` | Aspect ratio filter. **Values:** `tall`, `square`, `wide`, `panoramic` |
| `type` | `t` | Image type filter. **Values:** `face`, `photo`, `clip-art`, `line-drawing`, `animated` |
| `time` | `w` | Time uploaded/indexed. **Values:** `past-24-hours`, `past-7-days`, `past-month`, `past-year` |
| `time_range` | `wr` | Custom time range. Format: `'{"time_min":"MM/DD/YYYY","time_max":"MM/DD/YYYY"}'` |
| `delay` | `d` | Time to wait between downloading two images (in seconds, decimal values allowed). |
| `url` | `u` | Download images from a Google Images search URL. Paste the browser URL from Google Images page. |
| `single_image` | `x` | Download one image from its complete (absolute) URL. |
| `output_directory` | `o` | Main directory name for downloads. Defaults to 'downloads' in current path. |
| `image_directory` | `i` | Sub-directory inside output_directory. Defaults to keyword name. |
| `no_directory` | `n` | Download images directly in output_directory without sub-directories. No value needed. |
| `proxy` | `px` | Proxy for both the Google search (in Chrome) and the image downloads. Format: `IP:Port`, or with a scheme such as `http://IP:Port` or `socks5://IP:Port`. Chrome does not accept a username and password in this setting. |
| `similar_images` | `si` | Reverse image search. Downloads images similar to the provided image URL. |
| `specific_site` | `ss` | Download images only from a specific website/domain. |
| `print_urls` | `p` | Print image URLs to console (useful for debugging). No value needed. |
| `print_size` | `ps` | Print actual image size to console. No value needed. |
| `print_paths` | `pp` | Print absolute paths of downloaded images. Returns list when called from Python. No value needed. |
| `metadata` | `m` | Print image metadata (size, origin, attributes, description, URL). No value needed. |
| `extract_metadata` | `e` | Save metadata of all downloaded images to JSON file in `logs/` directory. No value needed. |
| `socket_timeout` | `st` | Socket connection timeout in seconds. Default is 10 seconds. Increase for slow connections. |
| `thumbnail` | `th` | Download image thumbnails in addition to full images. Saved in sub-directories. No value needed. |
| `thumbnail_only` | `tho` | Download only thumbnails without full-size images. Saved in sub-directories. No value needed. |
| `language` | `la` | Language of the results, as a code or a name: `fr`, `French`, `ar`, `Arabic`, `es`, `zh-CN`, ... The old names (`French`, `Chinese (Simplified)`, ...) still work. See [Languages & Countries](languages.md). |
| `country` | `cn` | Show results as seen from this country, as a two-letter code: `US`, `FR`, `MA`, `EG`, `MR`, ... |
| `prefix` | `pr` | Prefix to add before image filenames (useful for image identification). |
| `chromedriver` | `cd` | Path to chromedriver executable. Usually not needed as `webdriver-manager` handles this automatically. Format: `path/to/chromedriver` (Windows: `C:\\path\\to\\chromedriver.exe`) |
| `show_browser` | `sb` | Opens a visible Chrome window instead of running hidden in the background. Google shows CAPTCHAs much less often to a visible browser, and if it does show one you can solve it in the window and downloading continues by itself. No value needed, just add the flag. |
| `chrome_profile` | `cp` | Folder for a Chrome profile that is kept between runs, so Google cookies (including a solved CAPTCHA and the cookie consent screen) are remembered. Example: `-cp ~/.cuttings/chrome-profile`. Use a separate folder, not your everyday Chrome profile. |
| `captcha_timeout` | `cto` | How many seconds to wait for you to solve a CAPTCHA when using `show_browser`. Defaults to 300. |
| `threads` | `j` | Number of images to download at the same time. Defaults to 1. Images are still numbered in search-rank order. `-j 4` to `-j 8` is usually several times faster. |
| `max_size` | `ms` | Skip images larger than this many megabytes, e.g. `-ms 10`. |
| `redownload` | `rd` | Download images again even if they are already in the folder. By default, images a folder already has (listed in its `.downloaded_urls.txt`) are skipped and numbering continues after the existing files. |
| `user_agent` | `ua` | User-Agent header sent when downloading images. By default it identifies the tool (`cuttings/<version> (+https://github.com/ahmedEssyad/cuttings)`), which sites such as Wikimedia ask automated tools to do. If a site rejects it, pass a browser user-agent, e.g. `-ua "Mozilla/5.0 ..."`. |
| `safe_search` | `sa` | Enable Safe Search filter. Filter is OFF by default. No value needed. |
| `no_numbering` | `nn` | Disable ordered numbering prefix on downloaded images. No value needed. |
| `offset` | `of` | Skip first N images before downloading. Must be less than limit value. |
| `save_source` | `is` | Create text file with list of downloaded images and their source page URLs. Takes filename as value. |
| `no_download` | `nd` | Print URLs without downloading images. Useful for getting image URLs only. No value needed. |
| `silent_mode` | `sil` | Suppress all notification messages on terminal. Overrides all print arguments. No value needed. |
| `ignore_urls` | `iu` | Skip images whose URLs contain specified strings. Format: comma-separated values (e.g., `wikipedia.org,wikimedia.org`) |
| `help` | `h` | Show help message with usage information. |

## Important Notes

- **Mandatory Parameter:** If `single_image` or `url` parameter is not present, then `keywords` is mandatory. No other parameters are mandatory.
- **Chrome Requirement:** Chrome/Chromium browser is required for all downloads. Selenium is automatically installed as a dependency.
- **Chromedriver:** Automatically managed by `webdriver-manager`. Manual setup is rarely needed.
- **Reruns:** Running the same search into the same folder again does not overwrite anything. Images already downloaded are skipped, and new ones are numbered after the existing files.
- **Failed downloads:** Rate limiting (HTTP 429), temporary server errors (5xx), timeouts and dropped connections are retried up to 3 times. Images are written to a temporary `.part` file and only get their real name once complete, so failed downloads never leave broken files.
- **Exit codes:** `0` images were downloaded (some may have failed), `1` the tool could not run (for example Chrome is missing), `2` invalid arguments, `3` nothing was downloaded.

## Usage Examples

See the [Examples](examples.md) page for detailed usage examples of these arguments.
