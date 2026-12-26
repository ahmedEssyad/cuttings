"""One plain label for what may be done with a result, from what is known about its licence: 'free' (use it,
no credit needed), 'credit' (use it with the credit its licence asks for), 'permission' (the owner keeps the
rights: ask) or 'unknown'. It reads the licence a source states; it is not legal advice, and a search filter
("labeled for reuse") is Google's label, not the owner's word."""
import re

LABELS = {'free': 'free to use', 'credit': 'credit needed', 'permission': 'ask permission', 'unknown': 'unknown'}
FREE = re.compile(r'\b(cc0|public domain|pd[- ]|pdm|no known copyright|no restrictions)', re.I)
CREDIT = re.compile(r'\b(cc[- ]by|creative commons|attribution|gfdl|free art|ogl|open government|labeled-for-|'
                    r'labeled for)', re.I)
KEPT = re.compile(r'all rights reserved|keeps the rights|ask permission|belong to their creators|copyright ©|'
                  r'standard youtube licence|third-party page|rights reserved', re.I)


def label(record):
    """'free' | 'credit' | 'permission' | 'unknown' for a result or a manifest entry."""
    text = ' '.join(str(record.get(key) or '') for key in ('license', 'license_hint'))
    if FREE.search(text) and not re.search(r'\bcc[- ]by', text, re.I):
        return 'free'
    if CREDIT.search(text):
        return 'credit'
    if KEPT.search(text) or record.get('type') in ('video', 'news'):
        return 'permission'      # a video or an article belongs to who made it unless a licence says otherwise
    return 'unknown'


def text(record):
    return LABELS[label(record)]
