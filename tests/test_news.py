"""News: reading feeds, choosing stories, pictures and article text. Nothing here goes online."""
import time
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from logic import news

NOW = time.time()


def rss(*items) -> bytes:
    rows = "".join(
        f"<item><title>{t}</title><link>https://x/{i}</link><description>{d}</description>"
        f"<pubDate>{formatdate(NOW - 60 * i)}</pubDate>{extra}</item>" for i, (t, d, extra) in enumerate(items))
    return (f'<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>{rows}</channel></rss>').encode()


def answer(content: bytes = b"", kind="text/html; charset=utf-8"):
    return SimpleNamespace(content=content, text=content.decode(), encoding='utf-8', headers={'content-type': kind},
                           raise_for_status=lambda: None)


def story(title, topic='tech', source='A', age_h=1.0, link=None):
    return {'title': title, 'topic': topic, 'source': source, 'published': NOW - age_h * 3600,
            'link': link or title, 'image_url': 'i', 'summary': ''}


@pytest.fixture(autouse=True)
def no_previews():
    news._previews.clear()


class TestReading:
    def test_a_feed_becomes_clean_stories_with_the_largest_picture(self):
        media = ('<media:content url="https://p/small.jpg" width="140"/><media:content url="https://p/big.jpg" width="1200"/>')
        body = rss(("Ships &amp;amp; ports", "&lt;p&gt;Word one .&lt;/p&gt;", media), ("Best Buy promo code: 20% off", "", ""),
                   ("Gadget X Review: fine", "", ""), ("6 iPhone apps for your money", "", ""))
        with patch('requests.get', return_value=answer(body)):
            found = news.read_feed(('tech', 'A', 'https://f'))
        assert [s['title'] for s in found] == ["Ships & ports"]
        assert found[0]['image_url'] == "https://p/big.jpg" and found[0]['summary'] == "Word one."
        assert found[0]['topic'] == 'tech' and abs(found[0]['published'] - NOW) < 2

    def test_bbc_thumbnails_are_asked_for_in_full_size(self):
        entry = {'media_thumbnail': [{'url': 'https://ichef.bbci.co.uk/ace/standard/240/a.jpg', 'width': '240'}]}
        assert news.picture(entry) == 'https://ichef.bbci.co.uk/ace/standard/1024/a.jpg'

    def test_a_feed_that_fails_is_skipped(self):
        with patch('requests.get', side_effect=requests.Timeout()):
            assert news.read_feed(('tech', 'A', 'https://f')) == []

    def test_long_summaries_end_at_a_sentence_or_word(self):
        assert news.clean("One two three. Four five six seven", 20) == "One two three."
        assert news.clean("word " * 20, 22) == "word word word word…"

    def test_preview_picture_is_asked_once(self):
        page = b'<meta content="https://p/a.jpg?x=1&amp;y=2" property="og:image">'
        with patch('requests.get', return_value=answer(page)) as get:
            assert news.preview('https://a') == news.preview('https://a') == "https://p/a.jpg?x=1&y=2"
        assert get.call_count == 1


class TestChoosing:
    def test_topics_take_turns(self):
        stories = [story(f"{w} {t}", t, w) for t in news.TOPICS for w in ("alpha", "bravo")]
        assert [s['topic'] for s in news.choose(stories, NOW)] == ['world', 'tech', 'ai'] * 2

    def test_no_source_crowds_out_the_others(self):
        words = ("alpha", "bravo", "charlie", "delta", "echoes")
        stories = [story(w, source='Busy', age_h=0.1) for w in words] + [story("foxtrot", source='Quiet')]
        assert [s['source'] for s in news.choose(stories, NOW)] == ['Busy', 'Busy', 'Quiet']

    def test_old_stories_and_repeats_are_left_out(self):
        stories = [
            story("Senate passes chip export law", 'ai', 'A', link='same'), story("Other words", 'tech', 'A', link='same'),
            story("Chip export law passes senate vote", 'tech', 'B'), story("Yesterday's flood", 'world', 'C', age_h=30),
        ]
        assert [s['title'] for s in news.choose(stories, NOW)] == ["Senate passes chip export law"]


class TestFeedLines:
    def test_round_trip_and_forgiving_input(self):
        assert [news.parse_feed(news.feed_line(f)) for f in news.FEEDS] == news.FEEDS
        assert news.parse_feed("AI https://www.site.org/rss") == ('ai', 'site.org', 'https://www.site.org/rss')
        assert news.parse_feed("https://site.org/rss")[0] == 'world'
        assert news.parse_feed("") is None and news.parse_feed("tech something") is None


class TestArticleText:
    def test_paragraphs_inside_the_article(self):
        long = "This sentence is long enough to count as running text in a story."
        page = (f"<p>{long} Menu.</p><article><p>{long} 1</p><script>var p = '<p>no</p>';</script><p>Short</p>"
                f"<p>To display this content from YouTube, you must enable tracking and cookies.</p>"
                f"<p>{long} <a>2</a></p><aside><p>{long} ad</p></aside><p>{long} 3</p></article>")
        with patch('requests.get', return_value=answer(page.encode())):
            assert news.article_text('https://a') == [f"{long} 1", f"{long} 2", f"{long} 3"]

    def test_a_refusal_gives_nothing(self):
        with patch('requests.get', side_effect=requests.ConnectionError()):
            assert news.article_text('https://a') == []


def test_info_manager_survives_a_broken_collector():
    from logic.external import InfoManager
    with patch('logic.external.news.fetch', side_effect=ValueError()):
        assert InfoManager().get_news() == []
