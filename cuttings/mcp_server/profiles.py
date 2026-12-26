"""The project's profile: who the reel is about, from Wikidata, and what is wanted."""

import json
import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, browsing, state, transcripts
from cuttings.media import shapes, sizes, timed_words
from cuttings.research import asset_evidence, wiki


# ------------------------------------------------------------------ the project profile
PROFILE_FILE, CLAIMS_FILE = 'profile.json', 'claims.json'
WANT_LEVELS = ('exact', 'specific', 'related', 'generic')


def read_profile(project=None):
    try:
        with open(os.path.join(state.session.project_dir(project=project), PROFILE_FILE), encoding='utf-8') as f:
            found = json.load(f)
        return found if isinstance(found, dict) else {}
    except (IOError, OSError, ValueError):
        return {}


def save_profile(profile, project=None):
    with state.session.files_lock:
        transcripts.write_text(os.path.join(state.session.project_dir(project=project), PROFILE_FILE),
                    json.dumps(profile, indent=2, ensure_ascii=False, default=app.json_default) + '\n')


def shapes_wanted(profile=None, project=None):
    """The shapes the project's cut is rendered in, the main one first: the profile's 'shapes', else the
    shape of its edit_size, else none."""
    profile = read_profile(project) if profile is None else profile
    if profile.get('shapes'):
        return list(profile['shapes'])
    try:
        shape = shapes.of_size(sizes.parse_size(profile['edit_size'])) if profile.get('edit_size') else None
    except ValueError:
        shape = None
    return [shape] if shape else []


def tall_project(profile=None, project=None):
    """True when the project's main shape is taller than wide (9:16, 4:5)."""
    wanted = shapes_wanted(profile, project)
    return bool(wanted) and shapes.is_tall(wanted[0])


def short_videos(short):
    """Whether a video search looks for short vertical videos: what the caller said, else True for a tall
    project (native vertical footage fills the frame)."""
    return tall_project() if short is None else bool(short)


def project_entities(name=None, project=None):
    """The project's entities, or the one called name (an alias works too). A name not in the profile is
    used as it is (no aliases, domains or logo)."""
    entities = read_profile(project).get('entities') or []
    if not name:
        return entities
    found = entity_named(name, entities)
    return found or [{'name': name.strip(), 'aliases': []}]


def entity_named(name, entities):
    """[the entity called name]: its own name first (removing "European Commission" must not take "European
    Union", which lists it as an alias), else the one entity that has it as another name. [] when none, or
    when several share it (ambiguous)."""
    folded = timed_words.fold(name or '')
    own = [e for e in entities if timed_words.fold(e.get('name') or '') == folded
           or timed_words.fold(e.get('wikidata_name') or '') == folded]
    if own:
        return own[:1]
    alias = [e for e in entities if asset_evidence.found_in(name, [e])]
    return alias if len(alias) == 1 else []


def _named_people(entity, language='en'):
    """The entity's leaders with names and dates (one more Wikidata request), [] when it has none listed."""
    found = wiki.people(entity)
    if not found:
        return []
    try:
        return wiki.name_people(found, browsing.fetch_json(wiki.labels_url(sorted(set(p['id'] for p in found)), language)), language)
    except Exception:
        return []


def _named_products(entity, language='en'):
    """The entity's named products and brands on Wikidata (one more request), [] when it lists none."""
    ids = wiki.product_ids(entity)
    if not ids:
        return []
    try:
        return wiki.product_names(ids, browsing.fetch_json(wiki.labels_url(ids, language)), language)[:30]
    except Exception:
        return []


def wikidata_entity(name, wikidata_id=None):
    """(facts, entity json) for a name or a Q-id: the first match that is a real thing with a website or a
    logo (a company), else the first match."""
    if wikidata_id:
        if not re.match(r'^Q\d+$', wikidata_id):
            raise ToolError('wikidata_id looks like Q248.')
        options = [(wikidata_id, '', '')]
    else:
        options = wiki.candidates(browsing.fetch_json(wiki.entity_search_url(name, state.session.language or 'en')))
        if not options:
            raise ToolError('Nothing on Wikidata is called %r; give aliases and domains yourself.' % name)
    first = None
    language = (state.session.language or 'en').split('-')[0]
    for entity_id, _, _ in options[:4]:  # noqa: B007
        entity = (browsing.fetch_json(wiki.ENTITY_URL % entity_id).get('entities') or {}).get(entity_id) or {}
        facts = wiki.entity_facts(entity, (language,) if language != 'en' else ('en',))
        facts['people'] = _named_people(entity, language)
        facts['products'] = _named_products(entity, language)
        if first is None:
            first = (facts, entity)
        if facts['domains'] or wiki.logo_files(entity):
            return facts, entity
    return first


# ------------------------------------------------------------------ official material
def entity_with_facts(name):
    """A profile entity (looked up on Wikidata when the profile has no sites or channels for it)."""
    entity = dict(project_entities(name)[0])
    if not entity.get('domains') and not entity.get('youtube_channels') and not entity.get('not_on_wikidata'):
        facts, _ = wikidata_entity(entity['name'], entity.get('wikidata'))
        for key in ('domains', 'youtube_channels', 'tickers', 'colours', 'x'):
            entity.setdefault(key, facts[key])
            entity[key] = entity[key] or facts[key]
        entity.setdefault('wikidata', facts['id'])
        entity['aliases'] = entity.get('aliases') or facts['aliases']
        entity['people'] = entity.get('people') or facts.get('people') or []
    if 'people' not in entity and entity.get('wikidata'):
        try:
            data = browsing.fetch_json(wiki.ENTITY_URL % entity['wikidata'])
            entity['people'] = _named_people((data.get('entities') or {}).get(entity['wikidata']) or {},
                                             (state.session.language or 'en').split('-')[0])
        except Exception:
            entity['people'] = []
    return entity
