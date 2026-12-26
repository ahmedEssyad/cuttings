"""What a picture or a clip shows, and whether it shows what the line is about."""

import re
from urllib.parse import urlparse, unquote

from cuttings.media import mentions, timed_words


LEVELS = ('exact', 'specific', 'related', 'generic')
STOCK_SITES = ('shutterstock.', 'istockphoto.', 'gettyimages.', 'stock.adobe.', 'adobestock.', 'dreamstime.',
               'depositphotos.', '123rf.', 'pexels.', 'unsplash.', 'pixabay.', 'freepik.', 'vecteezy.',
               'alamy.', 'canstockphoto.', 'bigstockphoto.', 'pond5.', 'storyblocks.', 'stocksy.', 'envato.')


def level_rank(level):
    return LEVELS.index(level) if level in LEVELS else len(LEVELS)


def entity_names(entity):
    """The entity in the form media_tools.mentions() expects: name and aliases."""
    # its products and brands too: footage of an iPhone launch at a reseller is about Apple
    return {'name': entity['name'], 'aliases': [a for a in list(entity.get('aliases') or []) + list(entity.get('products') or [])
                                                if a]}


def found_in(text, entities):
    """{entity name: times named} in text (whole words; case, accents, possessives ignored)."""
    return mentions.mentions(text or '', [entity_names(e) for e in entities])


def found_in_picture(text, entities):
    """found_in() for text read in a picture, which adds noise after a name ('intel' read as 'intelo' or
    'INTELB' from the (R) mark): up to 2 extra letters still count. Not other changes ('inter' is a word)."""
    folded = mentions.fold_names(text)
    found = {}
    for entity in entities:
        forms = mentions.name_forms(entity_names(entity))
        if not forms or not folded:
            continue
        pattern = r'(?<!\S)(?:%s)\w{0,2}(?!\S)' % '|'.join(re.escape(f) for f in forms)
        count = len(re.findall(pattern, folded))
        if count:
            found[entity['name']] = count
    return found


# words that are written on products and signs without being a brand
COMMON_MARKS = set('''about above after again against also among around back below between both core desktop
processor processors graphics memory made china taiwan malaysia costa rica mexico japan korea vietnam philippines
inside edition series model gaming gamer gamers performance power speed ultra pro max plus mini mobile laptop
server data center wafer chip chips board ready with your what when where which from this that these those have
more most than then there their they them were will would could should into over under only other such very just
like make made much many some each every here here's gen generation tech technology technologies technical
the and for not but all any can new one two three four five six seven eight nine ten first last next best
world global international company corporation corp inc ltd limited group holdings north south east west
street avenue road building center centre store sale sales price open closed today tomorrow news live video
photo image official home internet wifi windows republic stock exchange market markets trading'''.split())


def other_marks(text, entities):
    """{mark: times}: brand-like words read in a picture that are not the entities' names - capitals
    ('GUNNIR', 'STRIX') or inner capitals ('ThinkPad'), 4+ letters, not common words."""
    names = set()
    for entity in entities:
        names.update(mentions.name_forms(entity_names(entity)))
    marks = {}
    for token in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", text or ''):
        word = token.lower()
        if word in COMMON_MARKS or any(word.startswith(n) and len(word) - len(n) <= 2 for n in names):
            continue
        if not (token.isupper() or re.search(r'[a-z][A-Z]', token)) or re.search(r'\d', token):
            continue
        marks[token.upper()] = marks.get(token.upper(), 0) + 1
    return marks


def url_words(url):
    """The words in an address: 'https://x.com/news/intel-core-ultra_launch.jpg' -> 'x com news intel core ...'"""
    parts = urlparse(url or '')
    return re.sub(r'[\W_]+', ' ', unquote('%s %s' % (parts.netloc, parts.path))).strip()


def metadata_text(entry):
    """What the asset came with that describes IT: titles, captions, alt text, the addresses' words,
    channel/author. Not the search query."""
    keys = ('title', 'caption', 'alt', 'description', 'page_title', 'headline', 'channel', 'uploader', 'author')
    values = [str(entry.get(k) or '') for k in keys]
    values += [url_words(entry.get(k)) for k in ('source_url', 'page')]
    return ' \n '.join(v for v in values if v)


def site_of(url):
    host = (urlparse(url or '').hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


def on_domain(url, domains):
    """True when the address is on one of the domains (or a subdomain: newsroom.intel.com is intel.com)."""
    host = site_of(url)
    return any(host == d or host.endswith('.' + d) for d in (d.lower().lstrip('.') for d in domains or []) if d)


def own_channel(entry, entity):
    """True when a video comes from the entity's own channel: its channel id (Wikidata P2397) in the video's
    channel id or address, or the channel's name is exactly the entity's name or one of its other names."""
    if entry.get('type') not in (None, 'video', 'clip'):
        return False
    ids = [c for c in entity.get('youtube_channels') or [] if c]
    where = ' '.join(str(entry.get(k) or '') for k in ('channel_id', 'channel_url', 'channel_home'))
    if any(c == entry.get('channel_id') or c in where for c in ids):
        return True
    channel = timed_words.fold(entry.get('channel') or '')
    names = [entity.get('name'), entity.get('wikidata_name')] + list(entity.get('aliases') or [])
    return bool(channel) and any(channel == timed_words.fold(n) for n in names if n and len(n) >= 3)


def is_stock(entry):
    return any(s in site_of(entry.get('page') or entry.get('source_url')) or s in site_of(entry.get('source_url'))
               for s in STOCK_SITES)


def judge(entity, entities, signals):
    """The verdict for one entity. signals: {'metadata': {name: n}, 'picture_text': {name: n},
    'logo': {name: inliers}, 'official': [names], 'stock': bool, 'exact_terms': [terms found], 'model': {...}}.
    Returns {'entity', 'shows': True/False/None, 'specificity', 'confidence': sure|likely|unsure, 'reasons',
    'others': [other listed entities seen in the picture]}."""
    name = entity['name']
    reasons, seen = [], False
    if signals.get('logo', {}).get(name):
        reasons.append('its logo is in the picture (%d matching points)' % signals['logo'][name])
        seen = True
    if signals.get('picture_text', {}).get(name):
        reasons.append('its name is written in the picture')
        seen = True
    # another brand written at least as often as the entity's name: a partner's or a rival's product
    # (an Intel Arc chip on a GUNNIR card is not an Intel product shot)
    # (strictly more often: "intel pentium" three times each is the maker's own product line)
    marks = signals.get('marks') or {}
    clear = set(signals.get('clear_marks') or [m for m, n in marks.items() if n >= 2])
    louder = sorted((m for m, n in marks.items() if m in clear and n >= 2 and
                     n > signals.get('picture_text', {}).get(name, 0)), key=lambda m: -marks[m])
    official = name in (signals.get('official') or [])
    if official:
        reasons.append('from its own website or channel')
    named = bool(signals.get('metadata', {}).get(name))
    if named:
        reasons.append('named in the %s' % ('caption' if signals.get('describes') else 'title or address'))
    others = sorted(set(n for n in list(signals.get('logo', {})) + list(signals.get('picture_text', {}))
                        if n != name and (signals.get('logo', {}).get(n) or signals.get('picture_text', {}).get(n))))
    model = (signals.get('model') or {}).get(name)
    if model:  # Claude looked at it (tag_asset): that answer wins
        shows = model.get('shows')
        reasons.append('Claude looked: %s' % (model.get('note') or ('shows it' if shows else "doesn't show it")))
        specificity = model.get('specificity') or ('specific' if shows else 'generic')
        return {'entity': name, 'shows': shows, 'specificity': specificity, 'confidence': 'sure',
                'reasons': reasons, 'others': others}
    exact = bool(signals.get('exact_terms'))
    if exact:
        reasons.append('the event or product is named: %s' % ', '.join(signals['exact_terms'][:3]))
    products = (signals.get('products') or {}).get(name) or []
    if products and named:
        reasons.append('its product is named: %s' % ', '.join(products[:3]))
    # the title is about this very product or event (a page that only names the company can show a rival's)
    about_it = named and bool(products or exact)
    if (seen and not louder) or official:
        specificity = 'exact' if exact else 'specific'
        confidence = 'sure' if seen else 'likely'
        shows = True
    elif seen and about_it:
        # louder than the entity, but the title is about its product: the maker of a partner's product, or the
        # entity's product in a shop (a reseller's sign) - only a look tells
        specificity, confidence, shows = 'related', 'unsure', None
        reasons.append('%s is written %d times, %s %d: %s\'s product, or %s\'s at %s (a retailer, a partner)? look, '
                       'then tag_asset' % (louder[0], marks[louder[0]], name, signals.get('picture_text', {}).get(name, 0),
                                           louder[0], name, louder[0]))
    elif seen:
        # e.g. an Intel Arc chip on a GUNNIR card: GUNNIR's product, not an Intel product shot
        specificity, confidence, shows = 'related', 'likely', False
        reasons.append('a %s product: %s is written %d times, %s %d' % (
            louder[0], louder[0], marks[louder[0]], name, signals.get('picture_text', {}).get(name, 0)))
    elif named and signals.get('describes'):
        # a caption that describes this very picture (Wikimedia Commons, the entity's own site); capitals in
        # it ("ROBERT N. NOYCE BUILDING") are names, not a rival brand
        specificity, confidence, shows = 'exact' if exact else 'specific', 'likely', True
    elif clear and about_it:
        # the title names the entity's product (or the event) and the picture another name: a reseller's
        # launch, a partner's stand, the entity's product in someone else's shop - or something else; look
        named_marks = sorted(clear, key=lambda m: -marks.get(m, 0))[:3]
        specificity, confidence, shows = 'related', 'unsure', None
        reasons.append('the picture names %s - a retailer, partner or another brand? look, then tag_asset'
                       % ', '.join(named_marks))
    elif clear:
        # another name is clearly written and the entity's is not: it shows something else
        named_marks = sorted(clear, key=lambda m: -marks.get(m, 0))[:3]
        specificity, confidence, shows = 'generic', 'likely', False
        reasons.append('the picture names %s, not %s' % (', '.join(named_marks), name))
    elif named:
        # only the page or the whole video is about it: a page about Intel can show a rival's card
        specificity, confidence, shows = 'related', 'unsure', None
    else:
        specificity = 'generic'
        shows, confidence = (False, 'sure') if others else (None, 'unsure')
        reasons.append('nothing ties it to %s' % name)
    if not seen and signals.get('marks') and not (clear and not (named and signals.get('describes'))):
        named_marks = sorted(signals['marks'], key=lambda m: -signals['marks'][m])[:3]
        reasons.append('the picture names %s' % ', '.join(named_marks))
    if signals.get('stock') and not seen and not official:
        specificity = 'generic'
        reasons.append('from a stock photo site')
    if others and not seen and not official:
        shows, confidence = False, 'sure'
        reasons.append('the picture shows %s instead' % ', '.join(others))
    return {'entity': name, 'shows': shows, 'specificity': specificity, 'confidence': confidence,
            'reasons': reasons, 'others': others}
