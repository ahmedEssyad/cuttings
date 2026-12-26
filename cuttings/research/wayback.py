"""The Internet Archive's Wayback Machine: when a page was first archived (its CDX index, free).

An archived copy proves the page existed by that day; it does not prove the picture was on it then."""
import datetime
from urllib.parse import urlencode

CDX = 'https://web.archive.org/cdx/search/cdx?'
SNAPSHOT = 'https://web.archive.org/web/%s/%s'


def earliest_query(address):
    """The CDX address listing the first successful capture of address (captures are sorted oldest first)."""
    return CDX + urlencode({'url': address, 'output': 'json', 'limit': '1', 'fl': 'timestamp,original',
                            'filter': 'statuscode:200'})


def parse_earliest(rows):
    """CDX JSON rows ([header, [timestamp, original]]) -> {'date': 'YYYY-MM-DD', 'snapshot': address} or None."""
    if not isinstance(rows, list) or len(rows) < 2 or len(rows[1]) < 2:
        return None
    stamp, original = rows[1][0], rows[1][1]
    try:
        day = datetime.datetime.strptime(stamp[:8], '%Y%m%d').date().isoformat()
    except ValueError:
        return None
    return {'date': day, 'snapshot': SNAPSHOT % (stamp, original)}
