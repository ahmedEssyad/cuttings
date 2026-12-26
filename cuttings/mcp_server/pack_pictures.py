"""Pictures for a line whose things to show were named ("Nouadhibou refinery", "petrol station Nouakchott"):
they are searched as they are, a result fits when its caption has most of one's words, and the same
photo is not offered twice."""

import functools
import math

from cuttings.mcp_server import candidates, line_reports
from cuttings.media import timed_words
from cuttings.research import picture_match, story_angles

MOST = 3                # things searched for a line
SHARE = 0.6             # of a thing's words the caption must have
GOOGLE, COMMONS, OFFICIAL = 6, 4, 6
SIDE, POINTS = 384, 800     # a photo is looked at this small, by this many points: enough to see a crop
PUBLISHED_WIDTH = 800   # pixels under which a picture is small on a published page


def cleaned(pictures):
    """The things to show as they are searched: no repeats, no empty ones."""
    pictures = [pictures] if isinstance(pictures, str) else pictures or []
    return list(dict.fromkeys(' '.join(str(p).split()) for p in pictures if str(p).strip()))[:MOST]


def look(line, entities, cache):
    """(what was found: candidates.find's records with 'for', the searches answered). A search answered at an
    earlier start is not sent again. entities: those the line names; the ones with a site of their own are
    asked there too."""
    asked, found = set(line.get('asked') or []), []

    def ask(key, search, **more):
        if key in asked:
            return
        answer = search()
        found.extend(dict(f, **more) for f in answer)
        if not any(f.get('failed') for f in answer):
            asked.add(key)
    for thing in cleaned(line['pictures']):
        ask('google %s' % thing, lambda: candidates.google(thing, GOOGLE, cache), **{'for': thing})
        ask('commons %s' % thing, lambda: candidates.commons(thing, COMMONS, cache), **{'for': thing})
    for entity in entities[:2]:
        if entity.get('domains') or entity.get('youtube_channels'):
            ask('official %s' % entity['name'], lambda: candidates.official(entity, '', OFFICIAL, cache))
    seen = set()
    return [f for f in found if f.get('failed') or not (f['id'] in seen or seen.add(f['id']))], sorted(asked)


def fit(record, pictures):
    """The first of the things to show that a caption names (most of its words), or None."""
    for thing in cleaned(pictures):
        words = set(story_angles.stem(w) for w in timed_words.fold(thing).split() if len(w) >= 3)
        if words and line_reports.matched(record, words) >= math.ceil(SHARE * len(words)):
            return thing
    return None


def small(record):
    return 0 < (record.get('width') or 0) < PUBLISHED_WIDTH


def in_turns(refs, thing_of):
    """refs with a different thing to show each time as long as there is one: not two refineries, then no port."""
    groups = {}
    for ref in refs:
        groups.setdefault(thing_of.get(ref), []).append(ref)
    out = []
    while any(groups.values()):
        out += [group.pop(0) for group in groups.values() if group]
    return out


def same_photo(first, second):
    """True when two picture files show one photo, cropped or resized."""
    return bool(first and second) and (first == second or _same(*sorted((first, second))))


@functools.lru_cache(maxsize=4096)
def _same(first, second):
    ours, other = _looked(first), _looked(second)
    if ours is None or other is None:
        return False
    return picture_match.hash_distance(ours[0], other[0]) <= picture_match.SAME_BITS or bool(
        picture_match.overlap(ours[1], other[1]))


@functools.lru_cache(maxsize=256)
def _looked(path):
    """(difference hash, features) of a picture file: looked at once, compared with every other suggestion."""
    from PIL import Image
    try:
        with Image.open(path) as picture:
            picture.draft('RGB', (512, 512))
            picture = picture.convert('RGB')
            return picture_match.difference_hash(picture), picture_match.features(picture, SIDE, POINTS)
    except Exception:       # a video, a damaged file: never "the same"
        return None
