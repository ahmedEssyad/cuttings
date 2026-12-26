"""Pages that are not the page: bot checks, errors, paywalls, sign-in gates, consent pages."""

import re


# Phrases of pages that block automated visitors or failed to load the article
BLOCKED_PAGE_PATTERNS = [
    (re.compile(r'just a moment|attention required.*cloudflare|checking your browser|verify you are (a )?human|'
                r'confirm (that )?you are (a )?human|are you a (human|robot)|i.m not a robot|unusual traffic|'
                r'press (&|and) hold|captcha', re.I), 'the site showed a bot check'),
    (re.compile(r'access denied|403 forbidden|you don.t have permission|request blocked|been blocked', re.I),
     'the site denied access'),
    (re.compile(r'^(404|page not found|not found)\b|this page (could not|can.t) be found|page (doesn.t|does not) exist|'
                r'can.t find (that|this|the) page|page (is )?no longer available', re.I),
     'the page was not found'),
]
# The HTTP status of the page itself (Chrome's Navigation Timing), e.g. 404 or 403
RESPONSE_STATUS_JS = """
const nav = performance.getEntriesByType('navigation')[0];
return nav && nav.responseStatus ? nav.responseStatus : 0;"""
# A visible password field in a dialog or in a box pinned over the page: a login prompt covering the content
LOGIN_OVERLAY_JS = """
for (const field of document.querySelectorAll('input[type="password"]')) {
  const r = field.getBoundingClientRect();
  if (r.width === 0 || r.height === 0) continue;
  for (let el = field; el && el !== document.body; el = el.parentElement) {
    if (el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true') return true;
    const position = getComputedStyle(el).position;
    if (position === 'fixed' || position === 'sticky') return true;
  }
}
return false;"""
# Block and error pages are titled with just a phrase like these, maybe followed by the site
# name ("Attention Required! | Cloudflare"). A normal headline can contain the same words
# ("Access denied to new users, says regulator"), so the whole title, without the site name,
# has to be the phrase.
BLOCK_PAGE_TITLE = re.compile(r'^\W*(just a moment|attention required|access denied|forbidden|403( forbidden)?|'
                              r'(error )?404( not found)?|page not found|not found|are you a robot|security check|'
                              r'verify you are human|request blocked|you have been blocked|are you a robot\??|'
                              r'(sorry, )?we can.t find (that|this|the) page|this page (could not|can.t) be found|'
                              r'page (is )?no longer available)\W*$', re.I)


def is_block_page_title(title):
    without_site_name = re.split(r'\s+[|\-\u2013\u2014]\s+', title or '')[0]
    return bool(BLOCK_PAGE_TITLE.match(without_site_name))


def blocked_reason(title, text):
    """Why a loaded page is not the article (bot check, access denied, not found), or None.
    Looks at the title when it is just a block-page phrase, and at the text only of short pages."""
    title, text = title or '', text or ''
    short_page = len(text.strip()) < 1500
    for pattern, reason in BLOCKED_PAGE_PATTERNS:
        if is_block_page_title(title) and pattern.search(title):
            return reason
        if short_page and pattern.search(title + '\n' + text[:600]):
            return reason
    return None


PAYWALL = re.compile(
    r'subscribe (now )?to (unlock|continue|read|keep reading)|try (unlimited|full) (digital )?access|already a subscriber|'
    r'to continue reading|subscribers? only|(this|the) (article|story) is (only )?(available|for|reserved for) (to )?'
    r'(subscribers|members)|sign up to (read|continue)|register (for free )?to (read|continue)|'
    r'create (a|your) free account|unlock (this|the) (article|story)|become a (subscriber|member) to read|'
    r'(enjoy|get) unlimited (digital )?access|see (all )?subscription options|subscribe to [^.]{1,40} to (read|continue)|'
    r'log ?in to (continue|read|keep reading)', re.I)
CONSENT_WORDS = re.compile(r'\b(cookies?|consent|privacy|partners|personal data|legitimate interest|preferences|'
                           r'tracking|advertis\w*|vendors?)\b', re.I)
# A free registration wall ("sign-in gate"): the site shows the start of the article and asks the reader to
# sign in or create a free account for the rest (the Guardian: "Enjoy reading ... Sign in now").
SIGNIN_GATE = re.compile(
    r"sign in to (continue|keep) reading|(register|sign up) (for free |free )?to (continue|keep) reading|"
    r"create (a|your) free account( to (continue|keep) reading)?|enjoy reading [^.\n]{0,80}\b(sign in|register)|"
    r"\bsign in now\b|it'?s quick and easy|you'?ve (reached|read) (your|all your|the) [^.\n]{0,40}free (articles|stories)|"
    r"log ?in or create a free account|register (now )?for free to (read|continue)", re.I)


def signin_gate_reason(text):
    """'the page asks the reader to sign in ...' when the text shows a sign-in gate, else None."""
    return ('the page shows a sign-in gate (a free account is asked for to read on)'
            if SIGNIN_GATE.search(text or '') else None)


def strip_gate_text(text):
    """The article text without the lines of a sign-in gate or a subscription pitch mixed into it."""
    lines = (text or '').split('\n')
    kept = [l for l in lines if not (len(l) < 400 and (SIGNIN_GATE.search(l) or PAYWALL.search(l)))]
    return '\n'.join(kept)


def paywall_reason(text):
    """'the page shows a subscription offer' when the text is a paywall pitch, else None."""
    return 'the page shows a subscription offer instead of the article' if PAYWALL.search(text or '') else None


# Headings of consent notices, which headline finders take for the article's headline (DW: "Your data. Your
# choice."). Several languages; whole phrases so a headline about privacy law is not one.
CONSENT_HEADING = re.compile(
    r"^\W*(your data[.,]? your choice|we value your privacy|we care about your privacy|your privacy (matters|choices?)|"
    r"(manage |about )?(your )?(cookie|privacy) (settings|preferences|choices|consent|notice|policy)|cookies? (on|at) [\w. ]{1,40}|"
    r"this (web)?site uses cookies|we use cookies|consent|privacy (settings|center|centre)|"
    r"vos donn[ée]es[.,]? votre choix|respect de (votre|la) vie priv[ée]e|nous utilisons des cookies|gestion des cookies|"
    r"ihre daten[.,]? ihre (wahl|entscheidung)|datenschutz(einstellungen|hinweis)?|wir verwenden cookies|"
    r"tus datos[.,]? tu (elecci[óo]n|decisi[óo]n)|utilizamos cookies|"
    r"i tuoi dati|utilizziamo i cookie|"
    r"ملفات تعريف الارتباط|خصوصيتك|نستخدم ملفات)\W*$", re.I)


def consent_heading(headline, around=''):
    """True when a found 'headline' is a consent notice's heading: the heading itself, or a short text whose
    lines around it are mostly consent words."""
    if CONSENT_HEADING.search((headline or '').strip()):
        return True
    found = set(m.lower().rstrip('s') for m in CONSENT_WORDS.findall(((headline or '') + ' ' + (around or ''))[:600]))
    return len(found) >= 3


def is_consent_text(text):
    """True when the start of the text is mostly a cookie/consent notice (several different such words)."""
    found = set(match.lower().rstrip('s') for match in CONSENT_WORDS.findall((text or '')[:1500]))
    return len(found) >= 4


def status_reason(status):
    """What an HTTP error status of the page means, or None for a normal page."""
    if status in (404, 410):
        return 'the page was not found (HTTP %d)' % status
    if status in (401, 403):
        return 'the site denied access (HTTP %d)' % status
    if status == 429:
        return 'the site is rate limiting (HTTP 429)'
    if status and status >= 500:
        return 'the site had an error (HTTP %d)' % status
    return None


def page_blocked_reason(browser):
    """Why the loaded page is not the content (HTTP error, bot check, access denied, not found), or None."""
    try:
        reason = status_reason(int(browser.execute_script(RESPONSE_STATUS_JS) or 0))
        if reason:
            return reason
        return blocked_reason(browser.title, browser.execute_script("return document.body ? document.body.innerText : '';"))
    except Exception:
        return None


def login_overlay_shown(browser):
    """True when a login prompt covers the page (e.g. Facebook or Instagram for logged-out visitors)."""
    try:
        return bool(browser.execute_script(LOGIN_OVERLAY_JS))
    except Exception:
        return False


# A challenge a person can answer on the page (Cloudflare, hCaptcha, reCAPTCHA, Arkose): such pages often
# answer HTTP 403 like a plain refusal does.
CHALLENGE_JS = r"""
return !!document.querySelector('iframe[src*="challenges.cloudflare.com"], iframe[src*="hcaptcha.com"], ' +
  'iframe[src*="recaptcha"]:not([src*="size=invisible"]), iframe[src*="arkoselabs"], #challenge-form, ' +
  '#challenge-stage, #challenge-running, .cf-turnstile');
"""


def challenge_shown(browser):
    """True when the page is a check a person can answer, read from the page itself (its words or the
    challenge's widget) - page_blocked_reason gives the HTTP status first, and a challenge answers 403 too."""
    try:
        text = browser.execute_script("return document.body ? document.body.innerText : '';") or ''
        return 'bot check' in (blocked_reason(browser.title, text) or '') or bool(browser.execute_script(CHALLENGE_JS))
    except Exception:
        return False
