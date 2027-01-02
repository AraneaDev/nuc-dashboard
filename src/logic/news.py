"""
News: the newest world, tech and AI stories from a set of feeds.

Each topic gets the same number of stories, no source may crowd out the others,
and the same story from two sources shows once. Pictures are asked for in a size
that fills the screen; when a feed has none, the article's own preview is used.
"""

import calendar
import hashlib
import html
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from itertools import zip_longest

import requests

logger = logging.getLogger(__name__)

TOPICS = {'world': "World", 'tech': "Tech", 'ai': "AI"}

# (topic, source, feed)
FEEDS = [
    ('world', 'BBC', 'https://feeds.bbci.co.uk/news/world/rss.xml'),
    ('world', 'New York Times', 'https://rss.nytimes.com/services/xml/rss/nyt/World.xml'),
    ('world', 'Al Jazeera', 'https://www.aljazeera.com/xml/rss/all.xml'),
    ('world', 'DW', 'https://rss.dw.com/rdf/rss-en-world'),
    ('world', 'France 24', 'https://www.france24.com/en/rss'),
    ('world', 'NPR', 'https://feeds.npr.org/1004/rss.xml'),
    ('world', 'ABC News', 'https://abcnews.go.com/abcnews/internationalheadlines'),
    ('tech', 'The Verge', 'https://www.theverge.com/rss/index.xml'),
    ('tech', 'Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'),
    ('tech', 'Wired', 'https://www.wired.com/feed/rss'),
    ('tech', 'Engadget', 'https://www.engadget.com/rss.xml'),
    ('tech', 'The Register', 'https://www.theregister.com/headlines.atom'),
    ('tech', 'TechCrunch', 'https://techcrunch.com/feed/'),
    ('ai', 'The Decoder', 'https://the-decoder.com/feed/'),
    ('ai', 'Wired', 'https://www.wired.com/feed/tag/ai/latest/rss'),
    ('ai', 'The Verge', 'https://www.theverge.com/rss/ai-artificial-intelligence/index.xml'),
    ('ai', 'TechCrunch', 'https://techcrunch.com/category/artificial-intelligence/feed/'),
]
DUTCH_FEED = ('world', 'NOS', 'https://feeds.nos.nl/nosnieuwsbuitenland')      # On the list until 1.0; see upgrade.py

PER_TOPIC = 8
PER_SOURCE = 2                                   # Per topic, so one busy feed can't fill it
MAX_AGE_H = {'world': 24, 'tech': 72, 'ai': 120}  # World news dates fastest
TIMEOUT = 8
MOST_FEEDS = 60
HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) RSS reader'}
# Shopping advice and programme announcements aren't news
SKIP = re.compile(r"\breview\b|pros and cons|nieuwsuur|week in pictures|promo code|coupon|\bdeals?\b|\bdiscount|% off|\$\d+ off"
                  r"|gift guide|^the \d* ?best |\bsave \$|^\d+ .*\b(apps|gadgets|gifts|accessories)\b", re.I)
WORDS = re.compile(r"[^\W_]{4,}")

_previews: dict[str, str | None] = {}  # Article link -> preview picture


def clean(text: str, limit: int = 0) -> str:
    """Plain text without markup, cut at a sentence or word when it's longer than limit."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    text = re.sub(r"\s+", " ", re.sub(r"The (post|article) .{0,200} (appeared|first appeared).*$", "", text, flags=re.S)).strip()
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    if not limit or len(text) <= limit:
        return text
    head = text[:limit]
    stop = max(head.rfind(". "), head.rfind("? "), head.rfind("! "))
    return head[:stop + 1] if stop > limit * 0.45 else head.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def picture(entry) -> str | None:
    """The entry's largest picture."""
    found = []
    for media in list(entry.get('media_content') or []) + list(entry.get('media_thumbnail') or []):
        if media.get('url') and media.get('medium', 'image') == 'image' and 'video' not in media.get('type', ''):
            try:
                width = int(float(media.get('width') or 0))
            except ValueError:
                width = 0
            found.append((width, media['url']))
    found += [(1, link['href']) for link in entry.get('links') or []
              if link.get('rel') == 'enclosure' and 'image' in link.get('type', '') and link.get('href')]
    if not found:
        body = ((entry.get('content') or [{}])[0].get('value') or '') + (entry.get('summary') or '')
        match = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)', body)
        if not match:
            return None
        found = [(0, html.unescape(match[1]))]
    url = max(found, key=lambda f: f[0])[1]
    return re.sub(r"(ichef\.bbci\.co\.uk/ace/standard)/\d+/", r"\1/1024/", url)


def preview(link: str) -> str | None:
    """The picture an article offers for link previews (og:image). Asked once per article."""
    if link not in _previews:
        if len(_previews) > 500:
            _previews.clear()
        _previews[link] = None
        try:
            page = requests.get(link, headers=HEADERS, timeout=TIMEOUT).text[:400_000]
            for tag in re.findall(r"<meta[^>]+>", page):
                if re.search(r'property=["\']og:image["\']', tag):
                    match = re.search(r'content=["\'](https?://[^"\']+)', tag)
                    _previews[link] = html.unescape(match[1]) if match else None
                    break
        except requests.RequestException as e:
            logger.info(f"No preview picture for {link}: {type(e).__name__}")
    return _previews[link]


_feeds: dict[tuple, tuple[bytes, list[dict]]] = {}        # By feed: a mark of its stories, and what was read in them


def read_feed(feed) -> list[dict]:
    """The stories of one feed; none when it doesn't answer."""
    topic, source, url = feed
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        # Most feeds say the same as ten minutes ago, apart from the time at the top, and reading one takes a while
        at = re.search(rb"<(?:item|entry)[\s>]", response.content)
        mark = hashlib.sha256(response.content[at.start() if at else 0:]).digest()
        if _feeds.get(feed, (b"",))[0] == mark:
            return [dict(story) for story in _feeds[feed][1]]
        import feedparser  # Takes a while to load, and the screen doesn't wait for it
        entries = feedparser.parse(response.content).entries
    except Exception as e:
        logger.warning(f"News feed {source} ({topic}) didn't answer: {type(e).__name__}")
        return []
    stories = []
    for entry in entries[:15]:
        when = entry.get('published_parsed') or entry.get('updated_parsed')
        title = clean(entry.get('title'))
        if not (when and title and entry.get('link')) or SKIP.search(title):
            continue
        stories.append({
            'title': title, 'summary': clean(entry.get('summary'), 260), 'image_url': picture(entry),
            'link': entry.link, 'published': calendar.timegm(when), 'source': source, 'topic': topic,
        })
    if len(_feeds) > MOST_FEEDS:        # Someone keeps changing the list
        _feeds.clear()
    _feeds[feed] = mark, [dict(story) for story in stories]
    return stories


def same_story(a: str, b: str) -> bool:
    """Whether two headlines share most of their longer words."""
    a, b = set(WORDS.findall(a.lower())), set(WORDS.findall(b.lower()))
    shared = len(a & b)
    return shared >= 3 and shared / min(len(a), len(b)) >= 0.6


def choose(stories: list[dict], now: float | None = None) -> list[dict]:
    """The newest of each topic, taking turns: world, tech, AI, world, …"""
    now = now or time.time()
    picked = {topic: [] for topic in TOPICS}
    links, titles = set(), []
    # AI first: its stories are often in the general tech feeds too
    for topic in ('ai', 'world', 'tech'):
        per_source = {}
        for s in sorted((s for s in stories if s['topic'] == topic), key=lambda s: s['published'], reverse=True):
            if len(picked[topic]) >= PER_TOPIC or now - s['published'] > MAX_AGE_H[topic] * 3600:
                break
            if per_source.get(s['source'], 0) >= PER_SOURCE or s['link'] in links:
                continue
            if any(same_story(s['title'], t) for t in titles):
                continue
            per_source[s['source']] = per_source.get(s['source'], 0) + 1
            links.add(s['link'])
            titles.append(s['title'])
            picked[topic].append(s)
    return [s for turn in zip_longest(*picked.values()) for s in turn if s]


def feed_line(feed) -> str:
    """How a feed is written in the settings: topic, source, address."""
    return " ".join(feed)


def parse_feed(line: str):
    """("tech", "Ars Technica", "https://…") from a settings line; None when it has no address.

    A line without a topic counts as world news; without a source it is named after its site."""
    *words, url = line.split() or [""]
    if not url.startswith(("http://", "https://")):
        return None
    topic = words.pop(0).lower() if words and words[0].lower() in TOPICS else 'world'
    return topic, " ".join(words) or url.split("/")[2].removeprefix("www."), url


def fetch(lines=None) -> list[dict]:
    """The stories to show. lines: feeds as written in the settings."""
    feeds = [f for f in map(parse_feed, lines or []) if f] or FEEDS
    with ThreadPoolExecutor(6) as pool:
        stories = choose([s for found in pool.map(read_feed, feeds) for s in found])
        missing = [s for s in stories if not s['image_url']]
        for story, url in zip(missing, pool.map(lambda s: preview(s['link']), missing), strict=True):
            story['image_url'] = url
    return stories


class _Paragraphs(HTMLParser):
    """The running text of an article page."""

    SKIP = {'script', 'style', 'figure', 'aside', 'nav', 'footer', 'header', 'form', 'button', 'noscript'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[bool, str]] = []  # (inside <article>, text)
        self._skip = self._article = 0
        self._text = None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == 'article':
            self._article += 1
        elif tag == 'p' and not self._skip:
            self._text = []

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == 'article':
            self._article = max(0, self._article - 1)
        elif tag == 'p' and self._text is not None:
            text = re.sub(r"\s+", " ", "".join(self._text)).strip()
            if len(text) > 50:
                self.found.append((self._article > 0, text))
            self._text = None

    def handle_data(self, data):
        if self._text is not None and not self._skip:
            self._text.append(data)


# Cookie, subscription and disclosure lines that sites put between their paragraphs
_NOISE = re.compile(r"you must enable|content you requested|accept money for coverage|prices are in usd|"
                    r"subscribe to|sign up for|newsletter|cookies|may earn (a|an) .*commission", re.I)


def article_text(link: str, limit: int = 40) -> list[str]:
    """An article's paragraphs as its page shows them, or [] when the site doesn't give any."""
    try:
        response = requests.get(link, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
        parser = _Paragraphs()
        parser.feed(response.content[:3_000_000].decode(response.encoding or 'utf-8', 'replace')
                    if 'charset' in response.headers.get('content-type', '') else response.content[:3_000_000].decode('utf-8', 'replace'))
    except Exception as e:
        logger.info(f"No text for {link}: {type(e).__name__}")
        return []
    found = [(within, text) for within, text in parser.found if len(text) > 240 or not _NOISE.search(text)]
    inside = [text for within, text in found if within]
    texts = inside if len(inside) >= 3 else [text for _, text in found]
    return list(dict.fromkeys(texts))[:limit]
