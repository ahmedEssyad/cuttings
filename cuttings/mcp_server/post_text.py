"""What a post says, as text, when the post itself cannot be cropped (a login wall over it, a post not found on the
page): its page's own sharing description (og:description, og:title), which social sites fill with the caption -
Instagram's '1,234 likes, 56 comments - nasa on December 19, 2026: "caption"'. Read from the page as served."""

import re

from cuttings.mcp_server import formatting, safety

SHARE_JS = r"""
const meta = (...names) => { for (const n of names) { const el = document.querySelector(
  'meta[property="' + n + '"], meta[name="' + n + '"]'); if (el && el.content) return el.content.trim(); } return ''; };
return {title: meta('og:title', 'twitter:title'), text: meta('og:description', 'twitter:description', 'description')};
"""
QUOTED = r'[\u201c"\u00ab](?P<text>.+)[\u201d"\u00bb]\.?\s*$'
# '1,234 likes, 56 comments - nasa on December 19, 2026: "..."' (Instagram, Threads)
COUNTED = re.compile(r'^(?P<counts>[^\n]*?\b(?:likes?|comments?|J\'aime|commentaires?)\b[^\n]*?)\s+-\s+(?P<who>[^\s:]+)'
                     r'\s+(?:on|le|el|am)\s+(?P<date>[^:]{4,40}):\s*' + QUOTED, re.S | re.I)
# 'NASA on Instagram: "..."'
NAMED = re.compile(r'^(?P<who>.{1,80}?)\s+(?:on|sur|en|auf)\s+[\w .]{1,20}:\s*' + QUOTED, re.S)
MOST = 2000


def read(browser):
    """{'caption', 'author', 'date', 'counts', 'from'} of the open page, or {} when it gives no text."""
    try:
        found = browser.execute_script(SHARE_JS) or {}
    except Exception:
        return {}
    return parse(found.get('title') if isinstance(found, dict) else '', found.get('text') if isinstance(found, dict) else '')


def parse(title, text):
    """The caption and who posted it, from a page's sharing title and description."""
    title, text = (title or '').strip(), (text or '').strip()
    counted = COUNTED.match(text)
    if counted:
        return {'caption': counted.group('text').strip(), 'author': counted.group('who'), 'date': counted.group('date').strip(),
                'counts': counted.group('counts').strip(), 'from': "the page's sharing description"}
    named = NAMED.match(title)
    if named:
        return {'caption': named.group('text').strip(), 'author': named.group('who'), 'from': "the page's sharing title"}
    if text:
        return {'caption': text, 'from': "the page's sharing description"}
    return {}


def reply(found):
    """The lines for a screenshot reply, the caption between the untrusted-content markers, or ''."""
    if not found.get('caption'):
        return ''
    about = ', '.join(p for p in ('by %s' % found['author'] if found.get('author') else '', found.get('date') or '',
                                  found.get('counts') or '') if p)
    return ('\nThe post as text (from %s%s - the caption as the site gives it, even where the post could not be '
            'cropped):\n%s\n%s\n%s' % (found['from'], '; ' + about if about else '',
                                      safety.UNTRUSTED_START % 'post text', formatting.short(found['caption'], MOST),
                                      safety.UNTRUSTED_END % 'post text'))
