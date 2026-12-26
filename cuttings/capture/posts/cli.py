"""The cuttings-capture command line."""

import argparse
import sys
import time

from cuttings.capture.posts import client
from cuttings.search import google_params


args_list = ["urls", "urls_file", "output_directory", "full_page", "selector", "padding", "width", "language",
             "max_height", "wait", "page_timeout", "accept_cookies", "cookies", "show_browser", "chrome_profile",
             "proxy", "chromedriver", "silent_mode", "scale", "contains", "post_date", "theme"]


def user_input():
    parser = argparse.ArgumentParser(description="Save screenshots of posts (X, Facebook, Instagram, Reddit, "
                                                 "LinkedIn, Threads, Bluesky, ...) or of any web page.")
    parser.add_argument('urls', nargs='*', help='links of the posts or pages')
    parser.add_argument('-f', '--urls_file', help='text file with one link per line', type=str)
    parser.add_argument('-o', '--output_directory', help='folder for the screenshots (default "downloads/screenshots")', type=str)
    parser.add_argument('-fp', '--full_page', help='capture the whole page instead of only the post', action='store_true')
    parser.add_argument('-s', '--selector', help='CSS selector of the part to capture (overrides the built-in post finder)', type=str)
    parser.add_argument('-ct', '--contains', help='on a profile or feed: the post that contains these words', type=str)
    parser.add_argument('-pdt', '--post_date', help='on a profile or feed: the post from this day (YYYY-MM-DD)', type=str)
    parser.add_argument('-th', '--theme', help='ask the site for its light or dark look', choices=['light', 'dark'])
    parser.add_argument('-sc', '--scale', help='render the screenshot this many times sharper, 1-3 (default 1; 2 suits video)',
                        type=float, default=1)
    parser.add_argument('-pd', '--padding', help='space around the post in pixels (default 16)', type=int, default=16)
    parser.add_argument('-wd', '--width', help='browser width in pixels (default 1000)', type=int, default=1000)
    parser.add_argument('-mh', '--max_height', help='cut full-page screenshots longer than this (default 20000)', type=int, default=20000)
    parser.add_argument('-wt', '--wait', help='seconds to wait for the post to appear (default 15)', type=int, default=15)
    parser.add_argument('-pt', '--page_timeout', help='seconds to wait for a page to load (default 30)', type=int, default=30)
    parser.add_argument('-ac', '--accept_cookies', help='click "Accept" on cookie banners first', action='store_true')
    parser.add_argument('-rc', '--reject_cookies', dest='cookies', action='store_const', const='reject',
                        help='click "Reject all" on cookie banners first (no tracking cookies)')
    parser.add_argument('-la', '--language', help='ask sites for pages in this language, as a code or a name: fr, French, ar, ...',
                        type=google_params.argparse_language)
    parser.add_argument('-sb', '--show_browser', help='use a visible Chrome window (needed to log in)', action='store_true')
    parser.add_argument('-cp', '--chrome_profile', help='Chrome profile folder kept between runs (keeps you logged in)', type=str)
    parser.add_argument('-px', '--proxy', help='proxy, e.g. 127.0.0.1:8080', type=str)
    parser.add_argument('-cd', '--chromedriver', help='path to the chromedriver executable (normally not needed)', type=str)
    parser.add_argument('-sil', '--silent_mode', help='print less output', action='store_true')
    arguments = vars(parser.parse_args())
    if not arguments['urls'] and not arguments['urls_file']:
        parser.error('give at least one link, or --urls_file')
    return arguments


# Exit codes: 0 = screenshots saved (some may have failed), 1 = could not run (Chrome missing),
# 2 = invalid arguments, 3 = nothing was saved
def main():
    arguments = user_input()
    start = time.time()
    saved, errors = client.PageCapture().download(arguments)
    if not arguments['silent_mode']:
        print("\nSaved %d screenshot%s. Errors: %d. Time taken: %.1f Seconds"
              % (len(saved), '' if len(saved) == 1 else 's', errors, time.time() - start))
    if not saved:
        sys.exit(3)


if __name__ == "__main__":
    main()
