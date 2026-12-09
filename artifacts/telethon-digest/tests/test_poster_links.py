import asyncio
import os
from unittest.mock import patch
from xml.etree import ElementTree as ET
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-bot-token")
os.environ.setdefault("DIGEST_SUPERGROUP_ID", "1")
os.environ.setdefault("DIGEST_TOPIC_ID", "1")

from benka_integrations.digest_html import _units
import poster
from models import DigestDocument, DigestItem, DigestSection, DigestStats, ModelMeta


class PosterLinkTests(unittest.TestCase):
    def test_lead_gets_source_link_from_matching_section_item(self) -> None:
        document = DigestDocument(
            digest_type="interval",
            title="Дайджест",
            period_label="08:00–11:00",
            lead=[
                "AI-инфраструктура снова сдвинулась к практическому продакшену: Foundry и агенты выходят в рабочий контур."
            ],
            new_glance=[],
            must_read=[],
            sections=[
                DigestSection(
                    folder="news",
                    tier="A",
                    folder_link=None,
                    items=[
                        DigestItem(
                            channel="AI Channel",
                            channel_url=None,
                            post_url="https://t.me/c/100/10",
                            summary="Foundry и агентные инструменты переходят в практический production-контур.",
                            kind="signal",
                        )
                    ],
                )
            ],
            low_signal=[],
            stats=DigestStats(channels_in_scope=1, new_posts_seen=1, posts_selected=1),
            model_meta=ModelMeta(model_id="gpt-5.5", tier="medium"),
        )

        html = poster.render_digest_html(document)

        self.assertIn('<b>AI Channel</b> <a href="https://t.me/c/100/10">→</a>', html)
        item = document.sections[0].items[0]
        item.extra_post_urls = [item.post_url, "https://t.me/c/100/11"]
        html = poster.render_digest_html(document)
        self.assertIn('<b>AI Channel</b> (<a href="https://t.me/c/100/10">→</a>, '
                      '<a href="https://t.me/c/100/11">→</a>)', html)
        self.assertEqual(html.count(item.post_url), 1)
        document.sections[0].items.append(DigestItem(
            channel="Second", channel_url=None, post_url="https://t.me/c/100/12",
            summary="A separate development.", kind="signal",
            extra_post_urls=["https://t.me/c/100/11"],
        ))
        self.assertIn("A separate development.", poster.render_digest_html(document))
        self.assertTrue(html.startswith("📰 "))
        self.assertIn("Главное</b>\n<blockquote>", html)

    def test_story_emphasis_escapes_channel_and_preserves_input(self):
        item = DigestItem(channel="A & B", channel_url=None, post_url="",
                          summary="Поставки: срок < 4 дней.", kind="signal")
        self.assertEqual(poster._story({"item": item, "sources": {}}),
                         "🔹 <b>Поставки:</b> срок &lt; 4 дней.\n<b>A &amp; B</b>")
        self.assertEqual(poster._icon("NEWS"), "🌐")
        self.assertEqual(poster._icon("other"), "📁")

    def test_header_separates_processed_and_selected_post_counts(self) -> None:
        document = DigestDocument(
            digest_type="interval",
            title="Дайджест",
            period_label="08:00–11:00",
            lead=["MarketTwits: крипторынок слабее."],
            new_glance=[],
            must_read=[],
            sections=[
                DigestSection(
                    folder="news",
                    tier="A",
                    folder_link=None,
                    items=[
                        DigestItem(
                            channel="MarketTwits",
                            channel_url=None,
                            post_url="https://t.me/c/100/10",
                            summary="Крипторынок слабее.",
                            kind="signal",
                        )
                    ],
                )
            ],
            low_signal=[],
            stats=DigestStats(
                channels_in_scope=366,
                new_posts_seen=57,
                posts_selected=16,
                active_channels_seen=7,
            ),
            model_meta=ModelMeta(model_id="gpt-5.5", tier="medium"),
        )

        html = poster.render_digest_html(document)

        self.assertIn("7 каналов · прочитано: 57 · отобрано: 16", html)

        document.title += " " + document.period_label
        item = document.sections[0].items[0]
        document.must_read = document.new_glance = [item]
        document.themes = [item.summary]
        document.low_signal = [item.summary, "Small & useful."]
        html = poster.render_digest_html(document)
        self.assertEqual(html.count(document.period_label), 1)
        self.assertEqual(html.count(item.summary), 1)
        self.assertEqual(html.count(item.post_url), 1)
        self.assertIn("Small &amp; useful.", html)
        self.assertIn("<blockquote expandable>", html)
        self.assertIn("<tg-emoji ", html)
        with patch.object(poster, "load_manifest", return_value={}), patch.object(poster, "connection"), \
                patch.object(poster, "send") as send, patch.dict(os.environ, BENKA_RUN_ID="test"):
            asyncio.run(poster.post_digest(document))
        args = send.call_args.kwargs
        self.assertEqual(args["text"], html)
        self.assertEqual(args["transport"].func, poster.tasks_telegram.transmit)
        self.assertEqual(args["target"], f"telegram:{poster.SUPERGROUP_ID}:{poster.TOPIC_ID}")

    def test_long_part_keeps_links_entities_and_astral_characters_intact(self):
        story = "🦊 &amp; " * 1200
        block = f'<a href="https://example.org">{story}</a>'
        parts = poster._apply_part_headers(poster._split_text(block))
        self.assertGreater(len(parts), 1)
        for part in parts:
            ET.fromstring("<root>" + part + "</root>")
            self.assertLessEqual(_units(part), 4096)
        self.assertEqual(sum(p.count("🦊") for p in parts), 1200)


if __name__ == "__main__":
    unittest.main()
