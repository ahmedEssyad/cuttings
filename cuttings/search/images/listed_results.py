"""The results Google lists in an image results page: each with its page, title, size and thumbnail."""
import json
import re

# Google's own record of each result (measured 1 Dec 2026): [0,"<id>",["<thumbnail>",h,w],["<picture>",h,w],
# ...,{"2003":[null,"<id>","<page>","<title>",...,"<site name>" (12),...,"<host>" (17),...]}]. It gives the
# page and title of every picture, its real size and a thumbnail address, for pictures of any file type.
LISTED = re.compile(r'\[\d,"[\w-]+",\["(https://[^"]+)",(\d+),(\d+)\],\["(https?://[^"]+)",(\d+),(\d+)\]')


def candidates(page, decode):
    """Every picture of a results page as the image search's candidate records, in rank order, or []."""
    candidates, seen = [], set()
    found = list(LISTED.finditer(page))
    for position, match in enumerate(found):
        link = decode(match.group(4))
        if link in seen:
            continue
        seen.add(link)
        end = found[position + 1].start() if position + 1 < len(found) else match.end() + 6000
        details = _details(page[match.end():min(end, match.end() + 6000)])
        kind = re.search(r'\.([a-zA-Z]{3,4})(?:\?|$)', link)
        host = details[17] if len(details) > 17 and isinstance(details[17], str) else ''
        page_url = details[2] if len(details) > 2 and isinstance(details[2], str) else ''
        if not host and page_url:
            host = re.sub(r'^https?://([^/]+).*', r'\1', page_url)
        candidates.append({
            'image_format': kind.group(1).lower() if kind else '', 'image_height': int(match.group(5)),
            'image_width': int(match.group(6)), 'image_link': link,
            'image_description': details[3] if len(details) > 3 and isinstance(details[3], str) else '',
            'image_host': host, 'image_source': page_url,
            'image_site_name': details[12] if len(details) > 12 and isinstance(details[12], str) else '',
            'image_thumbnail_url': decode(match.group(1))})
    return candidates

def _details(text):
    """The "2003" list of a result (page, title, site), or []."""
    start = text.find('"2003":[')
    if start < 0:
        return []
    start += len('"2003":')
    depth, quoted, position = 0, False, start
    while position < len(text):
        char = text[position]
        if quoted:
            if char == '\\':
                position += 1
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == '[':
            depth += 1
        elif char == ']':
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:position + 1])
                except ValueError:
                    return []
        position += 1
    return []
