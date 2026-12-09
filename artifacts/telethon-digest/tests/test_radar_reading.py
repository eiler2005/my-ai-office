import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from xml.etree import ElementTree as ET

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_daily as ai
import radar_reading as radar

END = datetime(2026, 12, 9, 7, tzinfo=timezone.utc)
START = END - timedelta(days=1)
URL = "https://author.example/p/field-study"
CLAIM = "The research team counted all incorrect answers in the second trial."
BODY = ("An independent experiment compared two AI assistants on anonymized forms. " + CLAIM + " ") * 6
NAMES = ["Author First", "Author Second"]


def page(body=BODY, *, by="Author First", date=START.isoformat(), extra=""):
    return (f'<meta name="author" content="{by}"><meta property="article:published_time" content="{date}">'
            f'<h1>Field study</h1>{extra}<article><p>{body}</p></article>').encode()


def answer(ref="a1", proof=CLAIM):
    return {"ref": ref, "title": "Как считали ошибки помощников", "summary": "Авторы сравнили двух помощников на обезличенных формах.",
            "points": [{"take": "Команда отдельно подсчитала ошибочные ответы во втором испытании.", "proof": proof}],
            "why": "Методику можно применить при сравнении двух собственных помощников."}


class PublisherTests(unittest.TestCase):
    def test_roster_includes_pairs_archive_and_public_origins(self):
        rows = json.loads(radar.CATALOG.read_bytes())
        self.assertEqual(len({r['id'] for r in rows}), 18)
        self.assertEqual(len({n for r in rows for n in r['people']}), 20)
        self.assertEqual(sum(r['id'] == 'lisanne-bainbridge' for r in rows), 1)
        self.assertTrue(all(set(r) == {'id', 'people', 'url'} and r['url'].startswith('https://') for r in rows))

    def test_atom_publication_date_and_author_inheritance(self):
        xml = b'<feed xmlns="http://www.w3.org/2005/Atom"><author><name>Author First</name></author><entry><link rel="alternate" href="https://author.example/post"/><updated>2026-12-09T05:00:00Z</updated></entry></feed>'
        entry, = radar._feed_entries(xml)
        self.assertIsNone(entry.date)
        self.assertEqual(entry.authors, 'Author First')
        rss = b'<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item><dc:creator>Author Second</dc:creator><link>https://author.example/p/a</link><pubDate>Wed, 09 Dec 2026 06:00:00 GMT</pubDate></item></channel></rss>'
        entry, = radar._feed_entries(rss)
        self.assertEqual(entry.authors, 'Author Second')
        self.assertLess(entry.date, END)

    def test_fulltext_byline_dates_and_access(self):
        entry = radar.Entry(URL, 'Original title', START, 'Author Second')
        article, _ = radar._extract(page(), URL, entry, NAMES, START, END)
        self.assertEqual(article.authors, ('Author First',))
        self.assertEqual(article.title, 'Original title')
        for raw in [page(by='Unlisted Writer', body=BODY + ' Author First'),
                    page(date=END.isoformat()), page(date='2025-01-02'), page(body='Abstract only'),
                    page(extra='<div class="paywall-jump"></div>'), page(body=BODY+' Subscribe to continue reading')]:
            with self.subTest(raw=raw[:90]):
                self.assertIsNone(radar._extract(raw, URL, entry, NAMES, START, END)[0])

    def test_only_real_evidence_and_selected_refs_can_render(self):
        a = radar.Article(URL, "Field study", START, ('Author First',), BODY)
        self.assertEqual(radar._cards({"articles": [answer("unknown"), answer(proof="An invented metric of 37 percent")]}, {"a1": a}), [])
        cards = radar._cards({"articles": [answer(), answer()]}, {"a1": a})
        self.assertEqual(len(cards), 1)
        cards[0]['title'] += ' <QA>'
        html = ai.render_edition(cards, START, END, dict(channels_in_scope=1, channels_read=1, active_channels=1, telegram_posts=1))
        root = ET.fromstring('<root>'+html+'</root>')
        self.assertEqual(root.find('.//a').get('href'), URL)
        self.assertIn('Зачем читать', html)
        self.assertIn('&lt;QA&gt;', html)
        self.assertNotIn(CLAIM, html)
        self.assertIn('Author First', html)


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_publisher_failure_isolated_and_reference_never_fetched(self):
        seen = []
        async def read(client, row, start, end):
            seen.append(row["id"])
            if row["id"] == "simon-willison":
                raise httpx.ReadTimeout("publisher timeout")
            return [], {}
        with patch.object(radar, "_read_publisher", read):
            articles, stats = await radar.collect(START, END)
        self.assertEqual(articles, [])
        self.assertNotIn("lisanne-bainbridge", seen)
        self.assertEqual(stats["checked_publishers"], len(seen) - 1)
        self.assertEqual(stats["unavailable_ids"], ["simon-willison"])

    async def test_foreign_redirect_never_receives_request(self):
        seen = []
        def handler(req):
            seen.append(req.url.host)
            return httpx.Response(302, headers={'location':'https://elsewhere.example/p/injected'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(ValueError):
                await radar._fetch(client, URL, {'author.example'})
        self.assertEqual(seen, ['author.example'])

    async def test_prior_receipts_and_current_indirect_links_dedupe(self):
        article = radar.Article(URL, "AI field study", START, ('Author Second',), BODY)
        general = dict(title="Исследование", summary="Сводка", rubric="news", urls=[], source_keys=["tg:1:2"],
                       sources=[dict(name="News", url="https://t.me/news/2")], pitch={"headline":"Редакционная идея"})
        source = SimpleNamespace(links=(URL,))
        model = SimpleNamespace(payload={"articles":[answer()]})
        with patch.object(radar, 'collect', AsyncMock(return_value=([article], {}))), \
             patch('benka_integrations.models.run_agent_json', return_value=model) as edit:
            cards, stats = await radar.review(START, END, [general], [], {"tg:1:2":source}, ai.AI_TERMS, 12)
            self.assertEqual([x['rubric'] for x in cards], ['radar'])
            self.assertEqual(cards[0]['sources'], [{'name':'Author Second','url':URL}, *general['sources']])
            self.assertEqual(cards[0]['pitch'],general['pitch'])
            self.assertEqual(stats['selected'], 1)
            edit.reset_mock()
            cards, stats = await radar.review(START, END, [general], cards, {}, ai.AI_TERMS, 12)
            edit.assert_not_called()
            self.assertEqual(cards, [general])

    async def test_empty_model_selection_and_optional_failure_preserve_edition(self):
        from benka_integrations.models import AgentRunError
        item = radar.Article(URL, "AI field study", START, ("Author First",), BODY)
        for response in (SimpleNamespace(payload={"articles":[]}), AgentRunError("timeout")):
            with patch.object(radar, 'collect', AsyncMock(return_value=([item], {}))), \
                 patch('benka_integrations.models.run_agent_json', side_effect=[response]):
                cards, stats = await radar.review(START, END, [], [], {}, ai.AI_TERMS, 12)
                self.assertEqual(cards, [])
                self.assertEqual(stats['selected'], 0)
