#  coding: utf-8
"""Language and country settings for Google searches, shared by every command.

Live tests (Nov 2026) on the Images, Videos, Short videos and News tabs showed:
- lr=lang_xx (results in that language) plus hl=xx (Google's own language) works on every tab;
  on the Videos tab it is strict and can leave few results.
- gl=CC (results as seen from that country) is safe everywhere.
- cr=countryCC (only sites from that country) emptied the Videos tab and did nothing on News,
  so it is not used.
"""

import functools
import os
import plistlib
import re
import shutil
import subprocess
import sys

# code: (English name, also accepted names). Google can restrict results (lr) to these languages.
RESULT_LANGUAGES = {
    'ar': ('Arabic',), 'bg': ('Bulgarian',), 'ca': ('Catalan',), 'cs': ('Czech',), 'da': ('Danish',),
    'de': ('German',), 'el': ('Greek',), 'en': ('English',), 'es': ('Spanish',), 'et': ('Estonian',),
    'fi': ('Finnish',), 'fr': ('French',), 'hr': ('Croatian',), 'hu': ('Hungarian',), 'id': ('Indonesian',),
    'is': ('Icelandic',), 'it': ('Italian',), 'iw': ('Hebrew',), 'ja': ('Japanese',), 'ko': ('Korean',),
    'lt': ('Lithuanian',), 'lv': ('Latvian',), 'nl': ('Dutch',), 'no': ('Norwegian',), 'pl': ('Polish',),
    'pt': ('Portuguese',), 'ro': ('Romanian',), 'ru': ('Russian',), 'sk': ('Slovak',), 'sl': ('Slovenian',),
    'sr': ('Serbian',), 'sv': ('Swedish',), 'tr': ('Turkish',),
    'zh-CN': ('Chinese (Simplified)', 'Chinese'), 'zh-TW': ('Chinese (Traditional)',),
}
# Languages Google cannot restrict results to; only its interface language (hl) is set, which
# still favours results in that language.
INTERFACE_ONLY_LANGUAGES = {
    'hi': ('Hindi',), 'bn': ('Bengali',), 'ur': ('Urdu',), 'fa': ('Persian', 'Farsi'), 'uk': ('Ukrainian',),
    'vi': ('Vietnamese',), 'th': ('Thai',), 'ms': ('Malay',), 'tl': ('Filipino', 'Tagalog'), 'sw': ('Swahili',),
    'am': ('Amharic',), 'ha': ('Hausa',), 'yo': ('Yoruba',), 'ta': ('Tamil',), 'te': ('Telugu',),
    'mr': ('Marathi',), 'pa': ('Punjabi',), 'gu': ('Gujarati',), 'kn': ('Kannada',), 'ml': ('Malayalam',),
    'az': ('Azerbaijani',), 'kk': ('Kazakh',), 'uz': ('Uzbek',), 'hy': ('Armenian',), 'ka': ('Georgian',),
    'sq': ('Albanian',), 'mk': ('Macedonian',), 'bs': ('Bosnian',), 'be': ('Belarusian',), 'af': ('Afrikaans',),
    'so': ('Somali',), 'ne': ('Nepali',), 'si': ('Sinhala',), 'km': ('Khmer',), 'my': ('Burmese',),
}
ALIASES = {'he': 'iw', 'zh': 'zh-CN', 'zh-hans': 'zh-CN', 'zh-hant': 'zh-TW', 'nb': 'no', 'fil': 'tl'}


def _lookup():
    table = {}
    for languages in (RESULT_LANGUAGES, INTERFACE_ONLY_LANGUAGES):
        for code, names in languages.items():
            table[code.lower()] = code
            for name in names:
                table[name.lower()] = code
    for alias, code in ALIASES.items():
        table[alias] = code
    return table


_LANGUAGE_LOOKUP = _lookup()


def language_code(value):
    """'fr', 'FR', 'French', 'he', 'Hebrew', 'Chinese (Simplified)' -> Google's code ('fr', 'iw', 'zh-CN').
    Raises ValueError for an unknown language."""
    if not value:
        return None
    code = _LANGUAGE_LOOKUP.get(value.strip().lower())
    if not code:
        raise ValueError("unknown language %r: use a code such as fr, ar, es, zh-CN or a name such as French"
                         % value)
    return code


def country_code(value):
    """'fr', 'FR' -> 'FR'. A two-letter country code (ISO 3166), e.g. US, FR, MR, MA, EG."""
    if not value:
        return None
    value = value.strip()
    if not re.match(r'^[A-Za-z]{2}$', value):
        raise ValueError("country must be a two-letter code such as US, FR, MA, EG or MR, not %r" % value)
    return value.upper()


# every tool takes the same names for a time range; these other ways of saying them are read as them
TIME_NAMES = ('past-hour', 'past-24-hours', 'past-7-days', 'past-month', 'past-year')
TIME_TBS = {'past-hour': 'qdr:h', 'past-24-hours': 'qdr:d', 'past-7-days': 'qdr:w', 'past-month': 'qdr:m',
            'past-year': 'qdr:y'}
HOURS = re.compile(r'^past-(\d+)-hours?$')     # past-12-hours: Google takes any number of hours (qdr:h12)
MOST_HOURS = 48
TIME_ALIASES = {'hour': 'past-hour', 'past-day': 'past-24-hours', 'day': 'past-24-hours', '24-hours': 'past-24-hours',
                '24h': 'past-24-hours', '1d': 'past-24-hours', 'today': 'past-24-hours', 'past-week': 'past-7-days',
                'week': 'past-7-days', '7-days': 'past-7-days', '7d': 'past-7-days', 'past-30-days': 'past-month',
                'month': 'past-month', '30d': 'past-month', 'past-12-months': 'past-year', 'year': 'past-year',
                'past-365-days': 'past-year'}


def time_name(value):
    """The tools' name of a time range ('past-week' -> 'past-7-days'), None for none; ValueError when unknown."""
    if value is None or not str(value).strip():
        return None
    if str(value).startswith('cdr:'):      # a period of dates (since/until), already in Google's form
        return str(value)
    name = re.sub(r'[\s_]+', '-', str(value).strip().lower())
    name = TIME_ALIASES.get(name, TIME_ALIASES.get(name.replace('last-', 'past-'), name.replace('last-', 'past-')))
    hours = re.match(r'^(?:past-)?(\d+)-?(?:h|hrs?|hours?)$', name)
    if hours and 1 <= int(hours.group(1)) <= MOST_HOURS:
        return 'past-hour' if int(hours.group(1)) == 1 else 'past-24-hours' if int(hours.group(1)) == 24 else \
            'past-%d-hours' % int(hours.group(1))
    if name not in TIME_NAMES:
        raise ValueError('time %r is not one of %s, or past-N-hours (N up to %d: past-12-hours); past-week and '
                         'past-day are read as past-7-days and past-24-hours' % (value, ', '.join(TIME_NAMES), MOST_HOURS))
    return name


def time_tbs(name):
    """Google's tbs value of a time name: 'past-7-days' -> 'qdr:w', 'past-12-hours' -> 'qdr:h12'; None for none."""
    hours = HOURS.match(name or '')
    if hours and name not in TIME_TBS:
        return 'qdr:h%d' % int(hours.group(1))
    return TIME_TBS.get(name)


def query_params(language=None, country=None):
    """URL parameters for a Google search: '&hl=fr&lr=lang_fr&gl=FR'."""
    params = ''
    code = language_code(language)
    if code:
        params += '&hl=' + code
        if code in RESULT_LANGUAGES:
            params += '&lr=lang_' + code
    country = country_code(country)
    if country:
        params += '&gl=' + country
    return params


def accept_language(language):
    """Accept-Language value for the browser, so sites serve their pages in that language:
    'fr' -> 'fr,en;q=0.5'. Google's old codes are turned into standard ones (iw -> he)."""
    code = language_code(language)
    if not code:
        return None
    standard = {'iw': 'he', 'no': 'nb', 'tl': 'fil'}.get(code, code)
    return standard + ('' if standard.startswith('en') else ',en;q=0.5')


def argparse_language(value):
    """argparse type for --language: accepts codes and names, gives a clear error otherwise."""
    import argparse
    try:
        return language_code(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def argparse_country(value):
    import argparse
    try:
        return country_code(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def all_languages():
    """(code, name) of every supported language, for --help and the docs."""
    names = [(code, names[0]) for code, names in RESULT_LANGUAGES.items()]
    names += [(code, names[0]) for code, names in INTERFACE_ONLY_LANGUAGES.items()]
    return sorted(names, key=lambda item: item[1])


# ------------------------------------------------------------------ the browser's own identity
# A headless Chrome says "HeadlessChrome" in its user agent. The original project replaced it with a fixed
# "Windows, Chrome 120" one, which on a Mac contradicted the client hints Chrome sends with the same request
# ("macOS", the real version) - measured 26 Nov 2026 with Chrome 158. The user agent is now the installed
# Chrome's own: its version, this computer's OS, in Chrome's reduced form (minor versions as zeros).
UA_PLATFORMS = {'darwin': 'Macintosh; Intel Mac OS X 10_15_7', 'win32': 'Windows NT 10.0; Win64; x64'}
# a screen that fits the headless window (headless Chrome reports 800x600 under a 1024x768 window)
HEADLESS_SCREEN = (1728, 1117)
HEADLESS_WINDOW = (1280, 1000)


@functools.lru_cache(maxsize=1)
def chrome_major_version():
    """The installed Google Chrome's major version (158), or None."""
    if sys.platform == 'darwin':
        for app in ('/Applications/Google Chrome.app', os.path.expanduser('~/Applications/Google Chrome.app')):
            try:
                with open(os.path.join(app, 'Contents', 'Info.plist'), 'rb') as f:
                    return int(str(plistlib.load(f)['CFBundleShortVersionString']).split('.')[0])
            except (IOError, OSError, KeyError, ValueError, plistlib.InvalidFileException):
                continue
        return None
    for name in ('google-chrome', 'google-chrome-stable', 'chrome', 'chromium', 'chromium-browser'):
        path = shutil.which(name)
        if path:
            try:
                out = subprocess.run([path, '--version'], capture_output=True, text=True, timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            found = re.search(r'(\d+)\.\d+\.\d+', out)
            if found:
                return int(found.group(1))
    return None


def phone_user_agent(major=None):
    """The user agent of this Chrome as a phone (Chrome for Android, reduced form), or None: what Chrome's own
    device mode sends, so sites that choose their phone page by it serve it."""
    major = major or chrome_major_version()
    if not major:
        return None
    return ('Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%d.0.0.0 Mobile '
            'Safari/537.36' % major)


def chrome_user_agent(major=None, platform=None):
    """The user agent of the installed Chrome as a regular (not headless) browser, or None."""
    major = major or chrome_major_version()
    if not major:
        return None
    system = UA_PLATFORMS.get(platform or sys.platform, 'X11; Linux x86_64')
    return 'Mozilla/5.0 (%s) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%d.0.0.0 Safari/537.36' % (system, major)
