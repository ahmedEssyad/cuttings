"""Settings of the image tool: its user agent, retries, the download record, redirects."""

import http.client
from urllib.request import HTTPRedirectHandler, URLError


from cuttings import __version__


# Identifies this tool to the sites images are downloaded from, as many of them ask
# automated clients to do (e.g. Wikimedia's User-Agent policy). Override with --user_agent.
DEFAULT_USER_AGENT = "cuttings/%s (+https://github.com/ahmedEssyad/cuttings)" % __version__
# HTTP status codes worth retrying: rate limiting and temporary server errors
RETRY_STATUS_CODES = (429, 500, 502, 503, 504)
# Images already downloaded to a folder are listed in this file, so reruns skip them
DOWNLOAD_RECORD_FILE = ".downloaded_urls.txt"
# Image links found in Google's results page source
IMAGE_URL_PATTERN = r'\["(https://[^"]+\.(?:jpg|jpeg|png|webp|gif)[^"]*?)"'
http.client._MAXHEADERS = 1000   # some image hosts send more headers than Python accepts by default


class GuardedRedirect(HTTPRedirectHandler):
    """Follows redirects only to addresses the guard accepts (see ImageSearch.url_guard)."""

    def __init__(self, guard):
        self.guard = guard

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        problem = self.guard(newurl)
        if problem:
            raise URLError('redirect to %s refused: %s' % (newurl, problem))
        return HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)
