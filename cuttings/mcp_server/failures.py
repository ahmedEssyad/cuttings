"""Turning failures into messages Claude can act on."""

import re

from cuttings.mcp_server import config, formatting, safety


def site(url):
    """The site of an address, for remembering which sites need the visible window:
    'https://m.facebook.com/x' -> 'facebook.com', 'https://news.bbc.co.uk/' -> 'bbc.co.uk'."""
    labels = safety.host_of(url).lower().split('.')
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ('co', 'com', 'org', 'net', 'gov', 'ac', 'edu'):
        return '.'.join(labels[-3:])
    return '.'.join(labels[-2:])


def refused(reason):
    return bool(reason) and any(word in reason for word in config.REFUSALS)


def captcha_message(what, window='The Chrome window', also=''):
    """The one message for a check that waits for the user, whatever tool met it."""
    return ('CAPTCHA shown: %s %s is in front and stays open: tell the user a CAPTCHA is shown and ask them to solve '
            'it there, then call this tool again. Nothing is closed and nothing more is sent there until it is '
            'solved%s. A user who will not solve it can close that window.' % (what, window, also))


def plain_error(error):
    """A short message for Claude instead of a raw Selenium error (with its stack and capabilities)."""
    text = str(error)
    if type(error).__name__ == 'UnexpectedAlertPresentException' or 'Alert Text' in text:
        match = re.search(r'Alert Text: (.*)', text)
        said = match.group(1).strip() if match else ''
        return 'the page showed a pop-up message%s' % (' ("%s")' % formatting.short(said, 80) if said and said != 'None' else '')
    if type(error).__name__ == 'TimeoutException' or 'timed out' in text.lower():
        return 'the page took too long to load'
    first = re.sub(r'^Message:\s*', '', text.strip().split('\n')[0])
    return formatting.short(first, 160) or type(error).__name__
