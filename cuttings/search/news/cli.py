"""The cuttings-news command line."""

import argparse
import sys
import time

from cuttings.search import google_params
from cuttings.search.news import client


args_list = ["keywords", "limit", "output_directory", "time", "sort_by_date", "safe_search", "deep", "language", "country",
             "links_only", "width", "max_height", "page_timeout", "delay", "redownload", "accept_cookies",
             "show_browser", "chrome_profile", "captcha_timeout", "proxy", "chromedriver", "silent_mode"]


def user_input():
    parser = argparse.ArgumentParser(description="Search Google News and save full-page screenshots of the articles.")
    parser.add_argument('-k', '--keywords', help='comma separated search keywords', type=str, required=True)
    parser.add_argument('-l', '--limit', help='number of articles per keyword (default 10, or 100 with --deep)', type=int)
    parser.add_argument('-o', '--output_directory', help='main download folder (default "downloads")', type=str)
    parser.add_argument('-w', '--time', help='how recent the articles are', type=str, choices=sorted(client.TIMES))
    parser.add_argument('-sd', '--sort_by_date', help='newest articles first instead of most relevant', action='store_true')
    parser.add_argument('-sa', '--safe_search', help='turn on Google SafeSearch', action='store_true')
    parser.add_argument('-la', '--language', help='language of the articles (also asks sites for that language when taking screenshots), as a code or a name: fr, French, ar, Arabic, es, zh-CN, ...',
                        type=google_params.argparse_language)
    parser.add_argument('-cn', '--country', help='show results as seen from this country, as a two-letter code: US, FR, MA, EG, MR, ...',
                        type=google_params.argparse_country)
    parser.add_argument('-dp', '--deep', help='dig deeper: search many result pages, several time ranges and newest-first, '
                        'and merge them without duplicates', action='store_true')
    parser.add_argument('-ac', '--accept_cookies', help='click "Accept" on cookie banners before taking the screenshot', action='store_true')
    parser.add_argument('-lo', '--links_only', help='only save and print the article links, no screenshots', action='store_true')
    parser.add_argument('-wd', '--width', help='browser width for the screenshots in pixels (default 1280)', type=int, default=1280)
    parser.add_argument('-mh', '--max_height', help='cut screenshots longer than this many pixels (default 20000)', type=int, default=20000)
    parser.add_argument('-pt', '--page_timeout', help='seconds to wait for an article to load (default 30)', type=int, default=30)
    parser.add_argument('-d', '--delay', help='seconds to wait between two articles', type=float)
    parser.add_argument('-rd', '--redownload', help='save articles again even if this folder already has them', action='store_true')
    parser.add_argument('-sb', '--show_browser', help='use a visible Chrome window; a CAPTCHA can then be solved in it', action='store_true')
    parser.add_argument('-cp', '--chrome_profile', help='Chrome profile folder kept between runs (remembers cookies and a solved CAPTCHA)', type=str)
    parser.add_argument('-cto', '--captcha_timeout', help='seconds to wait for a CAPTCHA to be solved (default 300)', type=int)
    parser.add_argument('-px', '--proxy', help='proxy for the search and the articles, e.g. 127.0.0.1:8080', type=str)
    parser.add_argument('-cd', '--chromedriver', help='path to the chromedriver executable (normally not needed)', type=str)
    parser.add_argument('-sil', '--silent_mode', help='print less output', action='store_true')
    return vars(parser.parse_args())


# Exit codes: 0 = articles saved (some may have failed), 1 = could not run (Chrome missing),
# 2 = invalid arguments, 3 = nothing was found or saved
def main():
    arguments = user_input()
    start = time.time()
    paths, errors = client.NewsSearch().download(arguments)
    saved = sum(len(files) for files in paths.values())
    if not arguments['silent_mode']:
        if arguments['links_only']:
            print("\nDone! Links saved.")
        else:
            print("\nSaved %d screenshot%s." % (saved, '' if saved == 1 else 's'))
        print("Total errors: " + str(errors))
        print("Total time taken: %.1f Seconds" % (time.time() - start))
    if not arguments['links_only'] and not saved:
        sys.exit(3)


if __name__ == "__main__":
    main()
