"""Limits, sizes and timings shared by the tools."""


# Pillow's protection against decompression bombs (a small file that decodes to gigabytes) stays on;
# fetched images are limited further. Our own screenshots (at most 1280 x 20000) are well below both.
MAX_FETCHED_PIXELS = 40000000
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
MAX_VIDEO_MB = 2000   # a two-hour talk in full HD is 0.8-1.5 GB; the size is checked before fetching
MAX_TITLE_CHARS, MAX_SNIPPET_CHARS = 200, 300
CACHE_MAX_AGE = 6 * 3600  # seconds; images fetched for contact sheets but never downloaded
MAX_QUOTE_CHARS = 400     # capture_quote is for citing a passage, not for copying articles
QUOTE_CONTEXT = 80        # pixels of surrounding text above and below a highlighted quote
MAX_FRAMES = 12
# Pillow can decode EPS/PostScript by running Ghostscript (a known code-execution risk) and many rare
# formats; pictures from the web are only decoded in these common formats.
SAFE_IMAGE_FORMATS = ['JPEG', 'PNG', 'GIF', 'WEBP', 'BMP', 'ICO']
# ffmpeg only reads local files, and only these containers: a "video" could be a playlist that makes
# ffmpeg fetch other files or addresses.
SOUND_CONTAINERS = {'mp3', 'wav', 'ogg', 'flac', 'aac', 'aiff', 'caf', 'amr', 'opus'}     # a sound alone
VIDEO_CONTAINERS = {'mov', 'mp4', 'm4a', '3gp', '3g2', 'mj2', 'matroska', 'webm', 'avi', 'flv', 'mpegts', 'gif'}
MEDIA_CPU_SECONDS, MEDIA_MEMORY = 120, 4 * 1024 ** 3
BROWSER_WAIT = 180        # seconds a tool waits for Chrome before saying it is busy
IDLE_CHECK = 30           # seconds between checks for an idle Chrome and for the session having ended
GOOGLE_SPACING = 2.0      # seconds between two Google result pages
GOOGLE_URL = 'https://www.google.com/'
# reasons (from screenshots.page_blocked_reason) that mean "the site refused this browser": worth a try in
# a visible window. "not found" or a server error would look the same there, so they do not open one.
REFUSALS = ('bot check', 'denied access', 'rate limiting')
MAX_ACTIVE_JOBS, KEEP_JOBS, KEEP_CACHED = 10, 50, 50
# Speed: several downloads at once (measured: 4 YouTube videos 22.0 s one after another, 7.2 s together; the
# line was full with one large video, 24.5 MB/s, so the gain is the ~5 s each video spends getting its info).
IMAGE_WORKERS = 8         # pictures fetched at the same time ...
PER_SITE = 4              # ... at most this many from one site (politeness; Wikimedia asks for it)
SEARCH_WORKERS = 12       # pictures fetched at the same time for a contact sheet
SEARCH_GRACE = 1.5        # seconds still given to better-ranked pictures once enough have arrived
MAX_SHOWN_IMAGES, SHEET_SIZE = 60, 24                     # search_images: pictures, and per contact sheet
# Sizes of what Claude is shown. An image costs about width x height / 750 tokens.
SHEET_COLUMNS, TILE_WIDTH, TILE_HEIGHT = 4, 280, 210     # contact sheet of up to 12: ~1120x750
TALL_SHEET = (6, 186, 330)                                # vertical videos: 6 tall tiles per row, ~1116x700
PART_HEIGHT = 1600                                        # screenshot parts (of a 1280 px wide page)
SHOWN_WIDTH = 1000                                        # parts and single images are shown this wide
ARTICLE_PART_CHARS = 12000                                # article text per part (~3k tokens)
