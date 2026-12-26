"""The cuttings-videos command line."""

import argparse
import sys
import time

from cuttings.search import google_params
from cuttings.search.videos import client


args_list = ["keywords", "limit", "output_directory", "short", "duration", "time", "safe_search", "language", "country",
             "links_only", "max_height", "delay", "show_browser", "chrome_profile",
             "captcha_timeout", "chromedriver", "silent_mode", "proxy"]


def user_input():
    parser = argparse.ArgumentParser(description="Search Google Videos and download the videos.")
    parser.add_argument('-k', '--keywords', help='comma separated search keywords', type=str, required=True)
    parser.add_argument('-l', '--limit', help='number of videos per keyword (default 10)', type=int, default=10)
    parser.add_argument('-o', '--output_directory', help='main download folder (default "downloads")', type=str)
    parser.add_argument('-sh', '--short', help="search Google's Short videos tab: YouTube Shorts, TikTok, Instagram and Facebook Reels", action='store_true')
    parser.add_argument('-du', '--duration', help='video length: short (<4 min), medium (4-20 min), long (>20 min)',
                        type=str, choices=sorted(client.DURATIONS))
    parser.add_argument('-w', '--time', help='upload time', type=str, choices=sorted(client.TIMES))
    parser.add_argument('-sa', '--safe_search', help='turn on Google SafeSearch', action='store_true')
    parser.add_argument('-la', '--language', help='language of the results, as a code or a name: fr, French, ar, Arabic, es, zh-CN, ...',
                        type=google_params.argparse_language)
    parser.add_argument('-cn', '--country', help='show results as seen from this country, as a two-letter code: US, FR, MA, EG, MR, ...',
                        type=google_params.argparse_country)
    parser.add_argument('-lo', '--links_only', help='only save and print the video links, do not download', action='store_true')
    parser.add_argument('-mh', '--max_height', help='highest video resolution to download, e.g. 360, 720, 1080 (default 720); '
                        'for vertical videos this is the width', type=int, default=720)
    parser.add_argument('-d', '--delay', help='seconds to wait between two video downloads', type=float)
    parser.add_argument('-sb', '--show_browser', help='use a visible Chrome window; a CAPTCHA can then be solved in it', action='store_true')
    parser.add_argument('-cp', '--chrome_profile', help='Chrome profile folder kept between runs (remembers cookies and a solved CAPTCHA)', type=str)
    parser.add_argument('-cto', '--captcha_timeout', help='seconds to wait for a CAPTCHA to be solved (default 300)', type=int)
    parser.add_argument('-px', '--proxy', help='proxy for the search and the downloads, e.g. 127.0.0.1:8080 or socks5://127.0.0.1:1080', type=str)
    parser.add_argument('-cd', '--chromedriver', help='path to the chromedriver executable (normally not needed)', type=str)
    parser.add_argument('-sil', '--silent_mode', help='print less output', action='store_true')
    return vars(parser.parse_args())


# Exit codes: 0 = videos downloaded (some may have failed), 1 = could not run (Chrome missing),
# 2 = invalid arguments, 3 = nothing was found or downloaded
def main():
    arguments = user_input()
    start = time.time()
    paths, errors = client.VideoSearch().download(arguments)
    if not arguments['silent_mode']:
        print("\nDone! Links saved." if arguments['links_only'] else "\nEverything downloaded!")
        print("Total errors: " + str(errors))
        print("Total time taken: %.1f Seconds" % (time.time() - start))
    if not arguments['links_only'] and not any(paths.values()):
        sys.exit(3)


if __name__ == "__main__":
    main()
