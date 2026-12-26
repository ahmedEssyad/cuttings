"""search_by_picture's replies: one picture's report and its record in the manifest, or many pictures as a
background job that ends with one table."""
import datetime
import json

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import picture_queries, picture_uploads, profiles, safety, state
from cuttings.media import credit_lines
from cuttings.research import line_evidence, provenance

STOP_AFTER_FAILURES = 2      # searches refused in a row after which a batch stops (Google is not pushed)


def problem(entry, include_flagged=False, upload=False):
    """Why a picture is not searched, or None. upload: the user agreed to send Google a copy of this one."""
    if entry.get('do_not_show') and not include_flagged:
        return ('mentions someone on the do-not-show list (%s): not searched. Ask the user first; '
                'include_flagged=True searches it' % ', '.join(entry['do_not_show']))
    if not upload and (not entry.get('source_url') or safety.url_problem(entry['source_url'])):
        return ('has no public address to search by (it was not downloaded from the web), and a picture is '
                'never uploaded without the user\'s OK. %s' % picture_uploads.ASK)
    return None


def one(entry, story_date=None, look_up=3, archive=True, refresh=False, upload=False):
    """(the reply's lines, the record kept in the manifest) for one picture."""
    result = picture_queries.search(entry, story_date, look_up, archive, refresh, profiles.project_entities(), upload)
    found, days = result['found'], result['cached_days']
    age = '' if days is None else '; from the last search, %s' % ('today' if days < 1 else '%d day%s ago'
                                                                  % (days, '' if days == 1 else 's'))
    how = ('searched by its address (%s), nothing uploaded' % entry.get('source_url') if not upload else
           'searched with a copy sent to Google (a JPEG of at most %d px, without the file\'s metadata), as the '
           'user agreed' % picture_uploads.MAX_SIDE)
    lines = ['%s: %s%s.' % (entry['id'], how, age)]
    lines += provenance.report(found, story_date)
    for label, asked in (('that page', result['archive']), ("the picture's own address", result['picture_archive'])):
        if not asked:
            continue
        first, why = asked
        if first:
            lines.append('Wayback Machine: %s was first archived on %s (%s); %s.' % (
                label, first['date'], first['snapshot'], 'the picture on it then is not checked'
                if label == 'that page' else 'a picture was at that address by then'))
        elif why or label == 'that page':
            lines.append('Wayback Machine: %s.' % (why or 'that page has no archived copy'))
    for card in result['reported']:
        if card.get('address') or card.get('address_note'):
            lines.append('  %s -> %s' % (card.get('title') or 'untitled', card.get('address') or card['address_note']))
    record = dict(provenance.record(found, story_date), searched=datetime.date.today().isoformat())
    own = result['picture_archive']
    if own and own[0]:
        record['picture_archived'] = own[0]
    if upload:
        record['uploaded'] = True
    if entry.get('frame_of'):
        _save_frame(entry['frame_of'], entry['at'], record)
        lines.append('Recorded on %s (frame_searches); its earliest-seen frame is what check_assets and '
                     'check_script use for the video.' % entry['frame_of'])
    elif not entry.get('unlisted'):
        _save(entry['id'], record)
    return lines, record


def block(record):
    """The record's main facts as a JSON block, for programs (the prose above it is for people)."""
    def place(card):
        return card and {k: card.get(k) for k in ('date', 'site', 'address', 'kind', 'confidence') if card.get(k)}
    larger = record.get('larger')
    facts = {'copies': record['copies'], 'checked': record['checked'], 'earliest': place(record.get('earliest')),
             'origin': place(record.get('origin')),
             'larger': larger and {'verified': True, 'size': '%sx%s' % (larger.get('width'), larger.get('height')),
                                   'id': larger.get('id'), 'address': larger.get('address')},
             'older_days': (record.get('older_than_story') or {}).get('days'), 'ours_cropped': record['ours_cropped']}
    return '```json\n%s\n```' % json.dumps(facts, ensure_ascii=False)


def _save(item, record):
    def change(entries):
        for entry in entries:
            if entry.get('id') == item:
                entry['picture_search'] = record
                if entry.get('evidence'):
                    entry['evidence'] = line_evidence.with_picture_search(entry['evidence'], record)
        return entries
    state.session.change_manifest(change)


def _save_frame(item, at, record):
    """A frame's search on its video's entry: every frame under frame_searches; the video's picture_search is
    the frame seen earliest (without its origin: a frame's origin is not the whole video's credit)."""
    def seen(found):
        return (found.get('earliest') or {}).get('date') or '9999'

    def change(entries):
        for entry in entries:
            if entry.get('id') == item:
                frames = dict(entry.get('frame_searches') or {}, **{'%g' % at: record})
                entry['frame_searches'] = frames
                first = min(frames, key=lambda k: (seen(frames[k]), float(k)))
                entry['picture_search'] = dict(frames[first], origin=None, larger=None, frame_at=float(first))
                if entry.get('evidence'):
                    entry['evidence'] = line_evidence.with_picture_search(entry['evidence'], entry['picture_search'])
        return entries
    state.session.change_manifest(change)


def many(job, entries, skipped, story_date, budget, look_up, archive, refresh):
    """Searches the pictures in order (the first matter most) within budget new searches; pictures searched
    in the last 30 days cost nothing. Returns the table's lines."""
    done, failed, left, misses = [], [], max(0, int(budget)), 0
    waiting = list(entries)
    while waiting and not (job is not None and job.cancel.is_set()) and misses < STOP_AFTER_FAILURES:
        entry = waiting[0]
        new = refresh or not picture_queries.cached(entry.get('sha256') or entry['id'])
        if new and not left:
            break
        waiting.pop(0)
        if job is not None:
            job.progress = 'picture %d of %d: %s' % (len(done) + len(failed) + 1, len(entries), entry['id'])
        try:
            done.append((entry, one(entry, story_date, look_up, archive, refresh)[1]))
            misses = 0
        except ToolError as e:
            failed.append('%s: %s' % (entry['id'], str(e).split('\n')[0][:160]))
            misses += 1
        left -= 1 if new else 0
    return table(done, failed, waiting, skipped, story_date, misses >= STOP_AFTER_FAILURES)


def table(done, failed, waiting, skipped, story_date=None, stopped=False):
    lines = ['%d picture%s searched%s.' % (len(done), '' if len(done) == 1 else 's',
                                         ' (story date %s)' % story_date if story_date else '')]

    def part(title, rows):
        lines.extend(['', '%s (%d):' % (title, len(rows))] + ['  ' + row for row in rows] if rows else [])
    part('OLDER PICTURES', [
        '%s: seen by %s on %s, %d days before the story' % (e['id'], r['earliest']['date'], r['earliest'].get('site') or '?',
                                                           r['older_than_story']['days'])
        for e, r in done if r.get('older_than_story')])
    part('Larger copies, verified', [
        '%s: %sx%s on %s, %.1f times our side - download([%r])' % (
            e['id'], r['larger'].get('width'), r['larger'].get('height'), r['larger'].get('site') or '?',
            r['larger']['times'], r['larger'].get('id')) for e, r in done if r.get('larger')])
    part('Origin differs from where it was downloaded', [
        '%s: %s (%s; %s) - downloaded from %s' % (e['id'], r['origin'].get('site') or '?', r['origin']['confidence'],
                                                 '; '.join(r['origin']['reasons']), e.get('site') or credit_lines.host(e))
        for e, r in done if r.get('origin') and r['origin'].get('site') and not credit_lines.same_place(e, r['origin'])])
    part('Credits to fix (credits() now names the origin, via the download site)', [
        '%s: %s' % (e['id'], credit_lines.origin_credit(dict(e, picture_search=r))[0]) for e, r in done
        if credit_lines.origin_credit(dict(e, picture_search=r))])
    part('Not searched: over the budget (search_by_picture again continues)', [e['id'] for e in waiting]
         if not stopped else [])
    part('Not searched: stopped after %d searches in a row failed' % STOP_AFTER_FAILURES,
         [e['id'] for e in waiting] if stopped else [])
    part('Failed', failed)
    part('Skipped', skipped)
    if done:
        lines += ['', 'search_by_picture(<id>) shows any of them in full (kept 30 days, no new search).']
    return lines
