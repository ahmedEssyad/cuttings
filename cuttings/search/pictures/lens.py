"""Google Lens by picture address (or, when agreed, by a picture file): its "Exact matches" tab, read
from the page.

Measured (29 Nov 2026, through the Google lane in the hidden Google browser): lens.google.com/uploadbyurl
redirects to a google.com search (udm=26) whose tab bar links "Exact matches" (udm=48), about 2 s a page.
Each exact match is a google.com/goto link (the real address is encoded: only a lookup gives it) whose card
shows the page title, Google's date for the page (not always), the picture's size, the site name and a
thumbnail: inline (data:) for the first few, else an encrypted-tbn0.gstatic.com address listed in the page
(google.ldi), loaded only when the card is drawn, so fetched directly. Enough to check and date a copy
without opening its page."""
import base64
import datetime
import io
import re
import time
from urllib.parse import quote

BY_ADDRESS = 'https://lens.google.com/uploadbyurl?url=%s&hl=en'
UPLOAD_PAGE = 'https://www.google.com/imghp?hl=en'
EXACT_TAB = 'udm=48'
UPLOAD_WAIT = 20          # seconds for Google to take the file and show its results
SIZE = re.compile(r'^(\d[\d,]*)\s*[x×]\s*(\d[\d,]*)$')
DATE_FORMATS = ('%b %d, %Y', '%B %d, %Y', '%d %b %Y')

# The tab links, whether the results area is there at all (a page that was not understood must never read
# as "no copies"), and each result card: its link, the lines of its text, its thumbnail.
READ_JS = r"""
const tabs = {};
for (const a of document.querySelectorAll('a[href*="udm="]')) {
  const m = a.href.match(/[?&]udm=(\d+)/);
  if (m && !tabs[m[1]]) tabs[m[1]] = a.href;
}
const seen = new Set(), cards = [];
for (const a of document.querySelectorAll('a[href^="/goto"], a[href^="https://www.google.com/goto"]')) {
  if (seen.has(a.href)) continue;
  seen.add(a.href);
  const lines = a.innerText.split('\n').map(s => s.trim()).filter(Boolean);
  // the first picture of the card: inline (data:) for the first few, else its address in google.ldi (the
  // page sets it when the card scrolls into view, which never happens in the hidden browser)
  const img = a.querySelector('img[id^="dimg_"]') || a.querySelector('img');
  const lazy = (window.google && google.ldi) || {};
  const src = img && (lazy[img.id] || img.src);
  if (lines.length) cards.push({link: a.href, lines: lines, thumbnail: src || null});
}
return {url: location.href, tabs: tabs, results: !!document.querySelector('#rso, #search, [role="main"]'),
        cards: cards};
"""


# Google Images' "Search by image" button opens the box holding the file field (measured 1 Dec 2026: the
# field is named encoded_image and is only in the page after the click; giving it a file sends it at once
# and lands on the same results page as a search by address, about 2 s later)
OPEN_UPLOAD_JS = r"""
const button = [...document.querySelectorAll('[aria-label]')]
  .find(e => /search by image/i.test(e.getAttribute('aria-label')));
if (button) button.click();
return !!button;
"""
FILE_FIELD = 'input[type=file][name=encoded_image], input[type=file]'


def upload(driver, path, wait=UPLOAD_WAIT, before_sending=None, sleep=time.sleep):
    """Gives the picture file at path to Google Images' "Search by image" on the open UPLOAD_PAGE and waits
    for the results page. Returns None, or why nothing could be searched ('...: nothing was uploaded' when
    the file never left). before_sending() is called right before the file goes (pacing)."""
    if not driver.execute_script(OPEN_UPLOAD_JS):
        return 'Google Images did not show its "Search by image" button: nothing was uploaded'
    fields = []
    for _ in range(20):
        fields = driver.find_elements('css selector', FILE_FIELD)
        if fields:
            break
        sleep(0.25)
    if not fields:
        return 'Google Images did not offer a field for a picture file: nothing was uploaded'
    if before_sending:
        before_sending()
    fields[0].send_keys(path)
    for _ in range(int(wait * 4)):
        sleep(0.25)
        if 'vsrid=' in driver.current_url or 'udm=' in driver.current_url:
            return None
    return 'the picture was sent, but Google showed no results page within %d s' % wait


def by_address(picture_url):
    """The Lens address that searches for the picture at picture_url (Google fetches it: nothing is uploaded)."""
    return BY_ADDRESS % quote(picture_url, safe='')


def read_page(driver):
    """{'url', 'tabs': {udm: address}, 'results': bool, 'cards': [raw cards]} of the open Lens page."""
    return driver.execute_script(READ_JS)


def exact_tab(page):
    """The address of the "Exact matches" tab of a page read with read_page, or None."""
    return (page.get('tabs') or {}).get(EXACT_TAB.split('=')[1])


def parse_date(text):
    for form in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, form).date().isoformat()
        except ValueError:
            pass
    return None


def parse_card(card):
    """A result card -> {'link', 'title', 'site', 'date', 'date_text', 'width', 'height', 'thumbnail'}."""
    lines = [line for line in card.get('lines') or [] if line not in ('·', '•')]
    found = {'link': card.get('link'), 'title': None, 'site': None, 'date': None, 'date_text': None,
             'width': None, 'height': None, 'thumbnail': card.get('thumbnail')}
    rest = []
    for line in lines:
        size = SIZE.match(line)
        if size and found['width'] is None:
            found['width'], found['height'] = (int(n.replace(',', '')) for n in size.groups())
        elif found['date_text'] is None and parse_date(line):
            found['date_text'], found['date'] = line, parse_date(line)
        else:
            rest.append(line)
    if rest:
        found['title'] = rest[0]
        found['site'] = rest[-1] if len(rest) > 1 else None
    return found


def thumbnail_picture(src):
    """The PIL picture of a data: thumbnail address, or None (an http thumbnail is fetched by the caller)."""
    match = re.match(r'data:image/[a-z+]+;base64,(.+)$', src or '', re.S)
    if not match:
        return None
    try:
        from PIL import Image
        picture = Image.open(io.BytesIO(base64.b64decode(match.group(1))))
        picture.load()
        return picture
    except Exception:
        return None
