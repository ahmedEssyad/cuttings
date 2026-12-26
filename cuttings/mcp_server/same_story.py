"""The same story from another outlet: when one outlet's page refuses the tool (a bot wall, HTTP 401/403) or its
Google link cannot be followed now, another outlet's report of the same event - the other headlines of its
find_stories group, else the news results of the project that share its key words."""

import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import formatting, refused_sites, state
from cuttings.research import story_angles

# what a refusal says (read_article's messages): a check, a refusal, a login prompt, a link not followed
REFUSAL = re.compile(r'refuse|denied|bot check|does not let the tool in|login prompt|could not be looked up|'
                     r'\b40[13]\b|CAPTCHA shown|Skipped: ', re.I)
MOST = 4
CLOSE_WORDS, CLOSE_SHARE = 3, 0.5     # without a group: words two headlines share, at least
GROUP_WORDS = 2                       # with one: words (not the topic's) it shares with the refused headline
READ = re.compile(r'^Status: (ok|partial|suspect)\b', re.M)     # read_article's statuses that carry the article


def has_text(reply):
    """True when a read_article reply carries the article (not a paywall, a cookie notice, a sign-in gate)."""
    return bool(READ.search(reply or ''))


def refused(message):
    return bool(REFUSAL.search(message or ''))


def outlet(record):
    return (record.get('source') or record.get('site') or '').strip().lower()


def others(record, most=MOST):
    """Other outlets' results about the same story as record (a news result), best first: its find_stories
    group, else the project's news results grouped with it by shared key words."""
    if not record or record.get('type') != 'news':
        return []
    words = story_angles.match_words(record.get('title')) - story_angles.match_words(record.get('story_topic'))
    scored = []
    for other_id in record.get('story_group') or []:
        if other_id == record.get('id'):
            continue
        try:
            other = state.session.result(other_id)
        except ToolError:
            other = None
        shared = len(words & story_angles.match_words(other.get('title'))) if other else 0
        if shared >= GROUP_WORDS:   # its group's headline must be close to this one too, not only to the group
            scored.append((-shared, len(scored), other))
    if not record.get('story_group'):   # no find_stories group: headlines close to this one
        for other in list(state.session.results.values()):
            if other.get('type') != 'news' or other.get('id') == record.get('id'):
                continue
            theirs = story_angles.match_words(other.get('title'))
            shared = len(words & theirs)
            if shared >= CLOSE_WORDS and shared >= CLOSE_SHARE * min(len(words), len(theirs)):
                scored.append((-shared, len(scored), other))
    found = [other for _, _, other in sorted(scored, key=lambda s: s[:2])]
    seen, chosen = {outlet(record)}, []
    for other in found:
        if outlet(other) not in seen and not refused_sites.of_record(other):    # one that refused before is left
            seen.add(outlet(other))
            chosen.append(other)
    return chosen[:most]


def listed(others_found):
    """The other outlets as a sentence to add to a refusal."""
    if not others_found:
        return ''
    return (' The same story from other outlets: %s - read_article one of them.'
            % '; '.join('%s (%s, %s)' % (r['id'], r.get('source') or r.get('site') or '?',
                                         formatting.short(r.get('title') or '', 70)) for r in others_found))


def instead(record, other, why):
    """The line above another outlet's text read in place of record's."""
    return ('%s (%s) could not be read: %s\nRead instead: the same story from %s (%s). Cite %s for what is below, '
            'not %s.\n' % (record.get('id'), record.get('source') or record.get('site') or '?',
                           formatting.short(why, 240), other.get('source') or other.get('site') or '?', other['id'],
                           other.get('source') or other.get('site') or 'that outlet',
                           record.get('source') or record.get('site') or 'the first outlet'))
