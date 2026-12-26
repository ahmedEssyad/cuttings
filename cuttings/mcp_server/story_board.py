"""The storyboard page: everything a project's research found, in one page the user opens in their own browser - the
story map's timeline (with each person's role on that date and the captures of each event's sources), the people
with their photos, who said what in time order, the check's open questions, the leads the searches found that
are not in the map yet, and the material collected. Written next to the project's files (storyboard.html), so
the pictures and clips are shown from where they are, nothing copied, nothing sent anywhere."""

import datetime
import os
import subprocess
import sys
import webbrowser

from cuttings.mcp_server import asset_checks, profiles, result_store, state, story_board_html, story_store
from cuttings.research import story_checks, story_map
from cuttings.search import google_links

FILE = 'storyboard.html'
LEAD_TOOLS = ('timeline', 'search_news', 'find_stories', 'search_posts', 'account_posts')
MOST_LEADS, MOST_MATERIAL = 120, 240
SHOWN_TYPES = ('image', 'screenshot', 'headline', 'quote', 'video', 'clip')


def _web(url):
    """An address the page may link to: http(s) only, never a Google redirect."""
    return url if url and str(url).startswith(('http://', 'https://')) and not google_links.is_google_link(url) else None


def _file(path, base):
    """A project file as the page reaches it (relative to the page), or None when it is not there."""
    if not path or not os.path.isfile(path):
        return None
    return os.path.relpath(path, base)


def _thumb(ref, base):
    return _file(os.path.join(base, 'thumbs', '%s.jpg' % ref), base)


def _material(entry, base):
    kind = entry.get('type')
    shown = entry.get('video_ready') if kind == 'image' and entry.get('video_ready') else entry.get('file')
    return {'id': entry.get('id'), 'kind': kind, 'file': _file(shown, base),
            'video': kind in ('video', 'clip') or str(shown or '').lower().endswith(('.mp4', '.mov', '.webm')),
            'title': entry.get('title') or entry.get('page_title') or entry.get('quote') or os.path.basename(shown or ''),
            'site': entry.get('site') or entry.get('outlet') or entry.get('channel'), 'url': _web(entry.get('source_url'))}


def build(project=None):
    """The page's data."""
    base = state.session.project_dir(project=project)
    story = story_store.load(project)
    entries = state.session.manifest(project)
    by_url = {}
    for entry in entries:
        if entry.get('type') in SHOWN_TYPES and entry.get('source_url'):
            by_url.setdefault(entry['source_url'], []).append(entry)
    people = {p['id']: p for p in story['people']}
    cited = set()

    def source_view(source):
        cited.update(v for v in (source.get('ref'), source.get('url')) if v)
        return {'site': source.get('site') or source.get('ref'), 'published': (source.get('published') or '')[:10],
                'title': source.get('title'), 'url': _web(source.get('url')), 'thumb': _thumb(source.get('ref'), base),
                'captures': [_material(e, base) for e in by_url.get(source.get('url'), [])]}

    def photo(person):
        entry = asset_checks.find_entry(entries, person['photo']) if person.get('photo') else None
        return _file(entry.get('video_ready') or entry.get('file'), base) if entry else None

    events = []
    for event in sorted(story['events'], key=lambda e: (story_map.first_day(e['date']), e['id'])):
        events.append({'id': event['id'], 'date': event['date'], 'kind': event.get('kind'), 'what': event['what'],
                       'people': [{'name': people[pid]['name'], 'roles': story_map.roles_at(people[pid], event['date']),
                                   'photo': photo(people[pid])} for pid in event.get('people') or [] if pid in people],
                       'sources': [source_view(s) for s in event.get('sources') or []]})
    questions = []
    for question, by_person in sorted(story_map.positions_by_question(story).items()):
        voices = []
        for pid, items in by_person.items():
            person = people.get(pid, {'name': pid})
            voices.append({'name': person['name'], 'photo': photo(person) if pid in people else None,
                           'positions': [dict(item, source=source_view(item['source']), latest=n == len(items) - 1)
                                         for n, item in enumerate(items)]})
        questions.append({'question': question, 'voices': voices})
    findings = [{'kind': kind, 'text': text} for kind, _, text in story_checks.check(story, story_store.read_refs(story))]
    records = {r.get('id'): r for r in result_store.all_records(project)}
    leads, seen = [], set()
    for search in reversed(result_store.searches(project)):
        if search.get('tool') not in LEAD_TOOLS:
            continue
        for rid in search.get('results') or []:
            record = records.get(rid)
            if not record or rid in seen or rid in cited or record.get('link') in cited:
                continue
            seen.add(rid)
            leads.append({'id': rid, 'title': record.get('title') or record.get('text', '')[:140],
                          'site': record.get('source') or record.get('site') or record.get('handle'),
                          'published': (record.get('published') or '')[:10], 'url': _web(record.get('link') or record.get('url')),
                          'thumb': _thumb(rid, base), 'search': search.get('query')})
    leads.sort(key=lambda l: (not l['published'], l['published']))
    material = [_material(e, base) for e in entries if e.get('type') in SHOWN_TYPES][-MOST_MATERIAL:]
    profile = profiles.read_profile(project)
    subject = ', '.join(e.get('name') for e in profile.get('entities') or [] if e.get('name')) or os.path.basename(base)
    return {'project': os.path.basename(base), 'subject': subject, 'language': profile.get('language') or '',
            'events': events, 'people': [dict(p, photo=photo(p)) for p in story['people']], 'questions': questions,
            'findings': findings, 'leads': leads[:MOST_LEADS], 'more_leads': max(0, len(leads) - MOST_LEADS),
            'material': [m for m in material if m['file']], 'today': datetime.date.today().isoformat()}


def write(project=None):
    """(path of the page, its data)."""
    data = build(project)
    path = os.path.join(state.session.project_dir(project=project), FILE)
    with open(path + '.part', 'w', encoding='utf-8') as f:
        f.write(story_board_html.render(data))
    os.replace(path + '.part', path)
    return path, data


def open_page(path):
    """In the user's own browser (not the tool's Chrome): the page is theirs to look at."""
    if sys.platform == 'darwin':
        subprocess.run(['open', path], check=False, timeout=15)
    else:
        webbrowser.open('file://' + path)
