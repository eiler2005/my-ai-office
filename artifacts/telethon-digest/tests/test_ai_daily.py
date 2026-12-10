import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ai_daily
from benka_integrations.digest_html import _units


END = datetime(2026, 9, 8, 7, tzinfo=timezone.utc)
START = END - timedelta(days=1)
C1, C2, C3, C4, C5 = (-100001, -100002, -100003, -100004, -100005)
SUMMARY = "Команда выпустила обновление модели и открыла параметры измерения скорости на своём тестовом стенде."


def ch(cid, *, broadcast=True):
    return {"id": cid, "name": f"Test & channel {abs(cid)}", "username": "test_source", "broadcast": broadcast}


def catalog(*channels):
    return {"read_only": True, "allowed_folder_names": ["mixed"], "read_batch_delay_sec": 0,
            "folders": [{"name": "mixed", "channels": list(channels)}], "ai_daily": {"enabled": True, "topic_id": 9}}


def telegram(ic, when, text="Example post"):
    return SimpleNamespace(id=ic, date=when, raw_text=text, entities=[])


class Telethon:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    async def iter_messages(self, cid, *, limit, offset_date):
        self.calls.append((cid, limit, offset_date))
        for row in self.rows[cid][:limit]:
            if isinstance(row, Exception):
                raise row
            yield row


def story(ref="s0001", **changes):
    return {"event_key": "team-example-model-release", "title": "Новая версия модели", "summary": SUMMARY,
            "region": "ru", "rubric": "news", "update": "", "refs": [ref], **changes}


def source(key="tg:1:123", *, url="https://t.me/test/123", links=()):
    return ai_daily.Source(key, "Publisher & Lab", url, END - timedelta(seconds=1), "example", links)


def long_view(**changes):
    return {"topic_key": "who-teaches-junior-staff", "title": "Кто вырастит следующего эксперта?",
            "case": "Операторы получили подсказки при разборе сложных обращений.",
            "change": "Если типовые случаи возьмёт модель, у новичков будет меньше возможностей узнать, где правила расходятся с практикой.",
            "conclusion": "Команде стоит оставить время на разбор исключений и проверять, кто способен решать их самостоятельно.",
            "refs": ["d1"], "proof": SUMMARY[:46].strip(), **changes}


class EditionContractTests(unittest.TestCase):
    def test_application_and_learning_require_source_evidence(self):
        def pack(ref, text):
            return ai_daily.Source(ref, "Редакция", f"https://example.test/{ref}", START, text)

        refs = {"a": pack("a", "Команда запустила пилот. Оператор сверил 45 счетов за смену."),
                "b": pack("b", "Опубликован учебный блок Оценка ответов модели с заданиями.")}
        case = story("a", rubric="case", stage="pilot", proof="Оператор сверил 45 счетов")
        lesson = story("b", rubric="learn", event_key="evaluation-course", title="Разбор оценки ответов",
                       material="Оценка ответов модели", exercise="Составьте таблицу ошибок на пяти примерах.",
                       summary="В уроке показано, как сравнить ответы модели с заранее размеченными примерами.")
        cases = ai_daily._validate({"stories": [case, lesson]}, refs, 12)
        cards = ai_daily._dedup(cases, refs, [])
        self.assertEqual([card["rubric"] for card in cards], ["case", "learn"])
        rendered = ai_daily.render_edition(cards, START, END, dict(channels_in_scope=2, channels_read=2,
                                                                  active_channels=2, telegram_posts=2))
        for label in ("Реальные кейсы", "Пилот", "Что изучить", "Попробовать"):
            self.assertIn(label, rendered)
        self.assertNotIn("proof", cards[0])
        self.assertFalse(ai_daily._dedup([{**case, "proof": "никто такого не сообщал"},
                                          {**lesson, "material": "другое пособие"}], refs, []))
        self.assertFalse(ai_daily._validate({"stories": [{**case, "stage": "planned"},
                                                         {**lesson, "exercise": ""}]}, refs, 12))

    def test_pitch_is_private_single_and_checked_against_author_and_history(self):
        pitch = {"headline": "Сколько сроков теряет ассистент?", "experiment": "Сверить два брифа на одной пачке писем.",
                 "measure": "Посчитать пропуски и ложные тревоги."}
        refs = {"s0001": source()}
        rows = ai_daily._validate({"stories": [story(pitch=pitch)]}, refs, 12)
        cards = ai_daily._dedup(rows, refs, [], author_posts=["С чего начать разметку"])
        self.assertEqual(cards[0]["pitch"], pitch)
        rendered = ai_daily.render_edition(cards, START, END, dict(channels_in_scope=1, channels_read=1,
                                                                  active_channels=1, telegram_posts=1))
        self.assertEqual(rendered.count("Что измерить"), 1)
        self.assertNotIn("pitch", ai_daily._dedup(rows, refs, [dict(cards[0], event_key="old-test", urls=[],
                                                 title="Ранее", summary="Старый сюжет")], author_posts=["Обзор"])[0])
        self.assertNotIn("pitch", ai_daily._dedup(rows, refs, [], author_posts=[pitch["headline"]])[0])
        self.assertNotIn("pitch", ai_daily._dedup(rows, refs, [])[0])
        self.assertNotIn("pitch", ai_daily._validate({"stories": [story(pitch={"experiment": "нет"})]}, refs, 12)[0])

    def test_schedule_and_pilot_windows_have_separate_identities(self):
        mode, start, end, sid = ai_daily.edition_window({"window_end": "2026-09-08T10:00:00+03:00"})
        self.assertEqual((mode, start, end), ("scheduled", START, END))
        _, _, _, pid = ai_daily.edition_window({"mode": "pilot", "window_end": "2026-09-08T07:00:00Z"})
        self.assertNotEqual(pid, sid)
        with self.assertRaises(ValueError):
            ai_daily.edition_window({"window_end": "2026-09-08T10:01:00+03:00"})
        with self.assertRaises(ValueError):
            ai_daily.edition_window({"mode": "pilot", "window_end": "2026-09-08T10:00:00"})

    def test_allowlist_exclusions_and_supplement_are_isolated(self):
        config = catalog(ch(C1), ch(C2, broadcast=False), ch(C3))
        config["folders"] += [{"name": "excluded", "channels": [ch(C3)]},
                              {"name": "not-allowed", "channels": [ch(C4)]}]
        config["excluded_folder_names"] = ["excluded"]
        config["allowed_channel_ids"] = [C4]
        config["ai_daily"]["channels"] = [ch(C1), ch(C2, broadcast=False), ch(C3), ch(C5)]
        self.assertEqual(set(ai_daily.scoped_channels(config)), {C1, C5})
        config["excluded_channel_ids"] = [str(C5)]
        self.assertEqual(set(ai_daily.scoped_channels(config)), {C1})
        with self.assertRaises(ValueError):
            ai_daily.scoped_channels({**config, "read_only": False})

    def test_last30_requires_a_dated_row_or_an_exact_telegram_url(self):
        matched = "https://example.test/linked-story"
        dated = "https://example.test/dated-story"
        rows = [
            {"url": dated + "?utm_source=feed", "published_at": "2026-09-08T09:00:00+03:00",
             "title": "Example updated release", "snippet": "Example source text with specifics"},
            {"url": "https://example.test/undated", "title": "Undated no corroboration", "snippet": "Example"},
            {"url": "https://example.test/old", "published_at": "2026-09-07T06:00:00Z",
             "title": "Old release", "snippet": "Not part of this edition"},
            {"url": "https://example.test/date-only", "published_at": "2026-09-08",
             "title": "Date only", "snippet": "A date without time fails exact window eligibility"},
            {"url": "https://example.test/no-secret?token=example", "published_at": "2026-09-08T06:00:00Z",
             "title": "Query beyond public identity", "snippet": "Not safe to link"},
        ]
        packet = {"preset_id": "personal-feed-v1", "status": "partial", "generated_at": "2026-09-08T06:30:00Z",
                  "reports": [{"status": "completed", "platform_posts": rows}],
                  "global_themes": [{"url": matched + "?utm_medium=feed"}]}
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "LAST30_DIR", Path(temporary)):
            path = Path(temporary) / "2026-09-08" / "0930-compact.json"
            path.parent.mkdir()
            path.write_text(json.dumps(packet))
            sources, corroboration = ai_daily._last30(START, END, {matched})
        self.assertEqual([entry.url for entry in sources], [dated])
        self.assertEqual(corroboration, {matched: {"url": matched, "name": "example.test"}})

    def test_validator_rejects_fabricated_refs_injected_links_and_non_russian(self):
        self.assertEqual(ai_daily._validate({"stories": [story()]}, {"s0001"}, 12), [story()])
        for item in (story("absent"), story(summary=SUMMARY + " https://example.test/injected"),
                     story(summary="A sufficiently long sentence completely in English with no translation."),
                     story(rubric=[])):
            with self.subTest(item=item), self.assertRaises(ValueError):
                ai_daily._validate({"stories": [item]}, {"s0001"}, 12)

    def test_dedup_matches_url_event_and_allows_material_update_only_on_new_source(self):
        link = "https://example.test/2026/release"
        refs = {"s0001": source(links=(link,)), "s0002": source("tg:1:124", url="https://t.me/test/124", links=(link,))}
        dup = story("s0002", event_key="other-spelling-same-release", title="Анонс нового выпуска")
        past = ai_daily._dedup([story(), dup], refs, [])
        self.assertEqual(len(past), 1)
        self.assertEqual(ai_daily._dedup([dup], refs, past), [])
        changed = "Команда открыла ранее недоступные веса и впервые предоставила лицензию для коммерческого применения."
        self.assertEqual(ai_daily._dedup([story(summary=changed, update=changed)], refs, past), [])
        updated = ai_daily._dedup([story("s0002", summary=changed, update=changed)], refs, past)
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["update"], changed)

    def test_candidate_budget_filters_before_editor_and_balances_by_channel(self):
        def candidate(key, text, *, link=""):
            message_id = int(key.rsplit(":", 1)[-1])
            return ai_daily.Source(key, "Example", f"https://t.me/t/{message_id}",
                                   START + timedelta(seconds=message_id), text, (link,) if link else ())

        matched = "https://example.test/2026/release"
        candidates = [candidate("tg:1:99", "Ключевая разработка нейросети на практике", link=matched),
                      candidate("tg:1:98", "Второй пост про OpenAI"), candidate("tg:2:97", "Госкомпания и ИИ"),
                      candidate("tg:3:96", "Новый налог на имущество"),
                      candidate("tg:4:95", "Дубль анонса Qwen", link=matched),
                      candidate("tg:5:94", "Вышел исходный код", link="https://anthropic.com/2026/source")]
        with patch.object(ai_daily, "MAX_EDITOR_SOURCES", 3):
            selected, topical = ai_daily._select_candidates(candidates)
        self.assertEqual(topical, 5)
        self.assertEqual({row.key for row in selected}, {"tg:1:99", "tg:2:97", "tg:5:94"})

    def test_renderer_escapes_sources_rubrics_forecast_region_and_paginate(self):
        item = story(title="<модель и бизнес>", rubric="forecast", region="mixed")
        cards = ai_daily._dedup([item], {"s0001": source()}, [])
        proof = {"channels_in_scope": 3, "channels_read": 2, "active_channels": 1, "telegram_posts": 10}
        rendered = ai_daily.render_edition(cards, START, END, proof, pilot=True)
        root = ET.fromstring("<root>" + rendered + "</root>")
        self.assertEqual([node.get("href") for node in root.iter("a")], ["https://t.me/test/123"])
        self.assertEqual(root.find(".//a").text, "→")
        self.assertIn("&lt;модель и бизнес&gt;", rendered)
        self.assertIn("Publisher &amp; Lab", rendered)
        self.assertIn("Неполный охват", rendered)
        self.assertIn("Прогнозы", rendered)
        self.assertNotIn("Практика", rendered)
        self.assertIn("Россия и мир", rendered)
        long_edition = ai_daily.render_edition(cards * 50, START, END, proof)
        chunks = ai_daily._apply_part_headers(ai_daily._split_text(long_edition))
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLess(_units(chunk), 4096)
            ET.fromstring("<root>" + chunk + "</root>")


class EditionRunTests(unittest.IsolatedAsyncioTestCase):
    async def test_long_view_requires_current_evidence_and_skips_empty_or_repeated_topics(self):
        cards = ai_daily._dedup([story()], {"s0001": source()}, [])
        old = dict(cards[0], event_key="other-pilot")
        previous = [(END - timedelta(days=8),
                     {"long_view": long_view(basis="old-case"), "status": "confirmed", "stories": []}),
                    (END - timedelta(days=1), {"status": "confirmed", "stories": [old]})]
        for edit in (None, long_view(), long_view(topic_key="new-question", refs=["w1"]),
                     long_view(topic_key="new-question", proof="Этого нет в источнике"),
                     long_view(topic_key="new-question", refs=["d1", "d1"]),
                     long_view(topic_key="new-question", change=SUMMARY)):
            with self.subTest(edit=edit), patch("benka_integrations.models.run_agent_json",
                                                return_value=SimpleNamespace(payload={"long_view": edit})):
                self.assertIsNone(await ai_daily._review_long_view(cards, previous, {}, END))
        new_draft = long_view(topic_key="training-on-exceptions", title="Кому поручат разбор исключений?",
                              conclusion="На сложных обращениях важно проверять навыки обеих смен.",
                              refs=["d1", "w1"], proof="Команда разобрала тридцать сложных обращений")
        original = ai_daily.Source(cards[0]["source_keys"][0], "Publisher", "https://t.me/test/123", START,
                                   "Команда разобрала\nтридцать сложных обращений за смену.")
        previous[0] = (END - ai_daily.LONG_VIEW_INTERVAL, previous[0][1])
        with patch("benka_integrations.models.run_agent_json",
                   return_value=SimpleNamespace(payload={"long_view": new_draft})):
            accepted = await ai_daily._review_long_view(cards, previous, {original.key: original}, END)
        self.assertEqual(accepted["topic_key"], new_draft["topic_key"])
        self.assertEqual(accepted["basis"], cards[0]["event_key"])

    async def test_scheduled_long_view_freezes_limits_weekly_cadence_and_escapes_html(self):
        cards = ai_daily._dedup([story()], {"s0001": source()}, [])
        draft = long_view(title="Поддержка & обучение <в команде>")
        request = {"window_end": END.isoformat()}
        client = Telethon({C1: [telegram(1, START, "AI research today")]})
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "STATE_DIR", Path(temporary)), \
                patch.object(ai_daily, "edit_sources", AsyncMock(return_value=cards)), \
                patch("benka_integrations.models.run_agent_json",
                      return_value=SimpleNamespace(payload={"long_view": draft})) as editor, \
                patch.object(ai_daily, "_deliver", side_effect=[RuntimeError("interrupted"), ["42"], ["43"]]) as send, \
                patch.dict("os.environ", {"DIGEST_SUPERGROUP_ID": "-1009999"}):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                await ai_daily.run_ai_daily(request, catalog(ch(C1)), client)
            pending = send.call_args.args[0]
            html = "\n".join(pending["chunks"])
            self.assertIn("Длинный взгляд", html)
            self.assertIn("Поддержка &amp; обучение &lt;в команде&gt;", html)
            for label in ("Что видно сейчас", "Что меняется", "Мой вывод"):
                self.assertIn(f"<b>{label}</b>", html)
            self.assertIn('<b>Publisher &amp; Lab</b> <a href="https://t.me/test/123">→</a>', html)
            for chunk in pending["chunks"]:
                ET.fromstring("<root>" + chunk + "</root>")
            self.assertNotIn("proof", pending["long_view"])

            next_day = {"window_end": (END + timedelta(days=1)).isoformat()}
            next_client = Telethon({C1: [telegram(2, END, "AI research tomorrow")]})
            preview = await ai_daily.run_ai_daily({**next_day, "dry_run": True}, catalog(ch(C1)), next_client)
            self.assertNotIn("Длинный взгляд", preview["preview"])
            await ai_daily.run_ai_daily(request, catalog(ch(C1)))
            self.assertEqual(send.call_args.args[0]["chunks"], pending["chunks"])
            await ai_daily.run_ai_daily(next_day, catalog(ch(C1)), next_client)
            self.assertNotIn("Длинный взгляд", "\n".join(send.call_args.args[0]["chunks"]))
            editor.assert_called_once()

    async def test_long_view_editor_failure_leaves_daily_news_available(self):
        from benka_integrations.models import AgentRunError

        cards = ai_daily._dedup([story()], {"s0001": source()}, [])
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "STATE_DIR", Path(temporary)), \
                patch.object(ai_daily, "edit_sources", AsyncMock(return_value=cards)), \
                patch("benka_integrations.models.run_agent_json", side_effect=AgentRunError("timeout")):
            preview = await ai_daily.run_ai_daily({"window_end": END.isoformat(), "dry_run": True},
                                                 catalog(ch(C1)), Telethon({C1: [telegram(1, START)]}))
            self.assertEqual(preview["status"], "dry_run")
            self.assertIn(cards[0]["title"], preview["preview"])
            self.assertNotIn("Длинный взгляд", preview["preview"])
            self.assertEqual(list(Path(temporary).glob("*.json")), [])

    async def test_author_article_only_edition_freezes_on_first_send(self):
        import radar_reading as radar

        config = catalog(ch(C1))
        config["ai_daily"]["radar_reading"] = True
        article = {"rubric": "radar", "event_key": "radar-study", "title": "Эксперимент",
                   "published": START.isoformat(), "summary": SUMMARY, "takes": ["Авторы сравнили две модели."],
                   "why": "Методику можно повторить.", "sources": [{"url": "https://example.org/study", "name": "Author"}],
                   "source_keys": ["radar:study"], "urls": ["https://example.org/study"], "update": "", "region": "unknown"}
        request = {"mode": "pilot", "window_end": END.isoformat()}
        client = Telethon({C1: [telegram(1, START)]})
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "STATE_DIR", Path(temporary)), \
                patch.object(ai_daily, "edit_sources", AsyncMock(return_value=[])), \
                patch.object(radar, "review", AsyncMock(return_value=([article], {"selected": 1}))) as review, \
                patch.object(ai_daily, "_deliver", return_value=["42"]) as send, \
                patch.dict("os.environ", {"DIGEST_SUPERGROUP_ID": "-1009999"}):
            receipt = await ai_daily.run_ai_daily(request, config, client)
            self.assertEqual(receipt["coverage"]["radar_reading"], {"selected": 1})
            self.assertEqual(receipt["message_ids"], ["42"])
            self.assertIn("Что пишут авторы Project Radar", send.call_args.args[0]["chunks"][0])
            self.assertEqual(await ai_daily.run_ai_daily(request, config), receipt)
            review.assert_awaited_once()
            send.assert_called_once()

    async def test_targeted_review_recovers_case_and_pitch_but_omits_unsourced_lesson(self):
        refs = {"base": source(), "case": ai_daily.Source("tg:2:5", "Лаборатория", "https://t.me/lab/5", START,
                "Команда испытала помощника. Оператор сверил 45 счетов за смену.")}
        rows = [story("base")]
        base = ai_daily._dedup(rows, refs, [])
        extra = story("case", title="Испытание на счетах", rubric="case", stage="pilot",
                      proof="Оператор сверил 45 счетов", event_key="pilot-invoices",
                      summary="В пилоте оператор сверил с помощью модели 45 счетов за одну смену.")
        lesson = story("case", rubric="learn", material="Помощник", exercise="Сравнить пять результатов вручную.")
        pitch = {"basis": "b1", "headline": "Как часто модель пропускает дедлайн?",
                 "experiment": "Сравнить два брифа на одной пачке писем и показать таблицу расхождений.",
                 "measure": "Число пропусков и ложных тревог."}
        mock = Mock(return_value=SimpleNamespace(payload={"stories": [extra, lesson], "pitch": pitch}))
        with patch("benka_integrations.models.run_agent_json", mock):
            cards = await ai_daily._review_desks(rows, base, refs, [], ["План на декабрь"], START, END)
        self.assertEqual([card["rubric"] for card in cards], ["case", "news"])
        self.assertEqual(cards[1]["pitch"]["headline"], pitch["headline"])
        html = ai_daily.render_edition(cards, START, END, dict(channels_in_scope=2, channels_read=2,
                                                               active_channels=2, telegram_posts=2))
        self.assertNotIn("Что изучить", html)
        with patch("benka_integrations.models.run_agent_json", return_value=SimpleNamespace(payload={"stories": [],
                                                                                        "pitch": None})):
            self.assertEqual(await ai_daily._review_desks(rows, base, refs, [], ["План"], START, END), base)

    async def test_author_comparison_reads_only_allowed_channel_and_respects_cutoff(self):
        picked = catalog(ch(C1))
        picked["ai_daily"]["editorial_channel_id"] = C2
        client = Telethon({C1: [telegram(12, START), telegram(11, START - timedelta(days=40))]})
        _, _, posts = await ai_daily._editorial_inputs(client, picked, START, END)
        self.assertEqual(posts, [])
        picked["ai_daily"]["editorial_channel_id"] = C1
        _, _, posts = await ai_daily._editorial_inputs(client, picked, START, END)
        self.assertEqual(posts, ["Example post"])
    async def test_invalid_editor_json_is_retried_without_changing_evidence(self):
        from benka_integrations.models import AgentRunError

        editorial = Mock(side_effect=[AgentRunError("Invalid JSON"), SimpleNamespace(payload={"stories": [story()]})])
        with patch("benka_integrations.models.run_agent_json", editorial):
            result = await ai_daily._editor_call([{"ref": "s0001", "text": "Example"}], prior=[], refs={"s0001"},
                                                 maximum=12, final=True, start=START, end=END)
        self.assertEqual(result, [story()])
        first, retry = (call.args[0] for call in editorial.call_args_list)
        self.assertTrue(retry.startswith(first))
        self.assertEqual([call.kwargs["prefer_reserve"] for call in editorial.call_args_list], [False, True])

    async def test_batch_timeout_preserves_validated_sibling_and_final_fallback(self):
        from benka_integrations.models import AgentRunError

        inputs = [ai_daily.Source(f"tg:1:{n}", "Publisher", f"https://t.me/news/{n}", START,
                                  "Example " + "x" * 7900) for n in range(10)]
        async def edit(rows, *, final, **kwargs):
            if final or rows[0]["ref"] == "s0001":
                raise AgentRunError("test deadline")
            return [story(rows[0]["ref"])]
        stats = {}
        with patch.object(ai_daily, "_editor_call", side_effect=edit):
            cards = await ai_daily.edit_sources(inputs, [], START, END, coverage=stats)
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0]["title"], story()["title"])
            self.assertEqual(stats, {"editor_batches": 2, "editor_failed_batches": 1, "editor_final_failed": True})
            previous = await ai_daily.edit_sources(inputs, cards, START, END, coverage={})
            self.assertEqual(previous, [])

    async def test_full_editor_outage_is_recoverable_without_empty_edition_or_send(self):
        from benka_integrations.models import AgentRunError

        data = {"mode": "pilot", "window_end": END.isoformat()}
        client = Telethon({C1: [telegram(1, START, "AI research today")]})
        with tempfile.TemporaryDirectory() as tmp, patch.object(ai_daily, "STATE_DIR", Path(tmp)), \
                patch.dict("os.environ", {"DIGEST_SUPERGROUP_ID": "-1009999"}), \
                patch.object(ai_daily, "_editor_call", side_effect=AgentRunError("deadline")), \
                patch.object(ai_daily, "_deliver") as send:
            result = await ai_daily.run_ai_daily(data, catalog(ch(C1)), client)
            self.assertEqual((result["status"], result["reason"]), ("degraded", "incomplete_editorial_review"))
            self.assertEqual(list(Path(tmp).glob("*.json")), [])
            send.assert_not_called()

    async def test_disabled_catalog_does_not_read_even_in_dry_run(self):
        picked = catalog(ch(C1))
        picked["ai_daily"]["enabled"] = False
        client = Telethon({C1: [telegram(1, START)]})
        with self.assertRaises(PermissionError):
            await ai_daily.run_ai_daily({"mode": "pilot", "window_end": END.isoformat(), "dry_run": True}, picked, client)
        self.assertEqual(client.calls, [])

    async def test_fixed_read_crosses_legacy_limit_and_tracks_failures(self):
        rows = [telegram(100, END)] + [telegram(i, END - timedelta(seconds=i), "Current") for i in range(60, 0, -1)]
        rows += [telegram(101, START), telegram(102, START - timedelta(seconds=1))]
        client = Telethon({C1: rows, C2: [RuntimeError("fixture failure")]})
        posts, stats = await ai_daily.read_window(client, catalog(ch(C1), ch(C2)), START, END)
        self.assertEqual(len(posts), 61)
        self.assertEqual(stats, {"channels_in_scope": 2, "channels_read": 1, "active_channels": 1,
                                 "failed_channels": 1, "truncated_channels": 0, "telegram_posts": 61})
        self.assertEqual([cid for cid, _, _ in client.calls], [C1, C2, C2])
        self.assertTrue(all(offset_date == END for _, _, offset_date in client.calls))

    async def test_pagination_truncation_not_reported_as_read(self):
        rows = [telegram(i, END - timedelta(seconds=i)) for i in range(1, 5)]
        with patch.object(ai_daily, "PAGE_LIMIT", 2):
            _, stats = await ai_daily.read_window(Telethon({C1: rows}), catalog(ch(C1)), START, END)
        self.assertEqual(stats["truncated_channels"], 1)
        self.assertEqual(stats["channels_read"], 0)

    async def test_empty_edition_is_distinct_from_failed_read(self):
        data = {"mode": "pilot", "window_end": END.isoformat(), "dry_run": True}
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "STATE_DIR", Path(temporary)), \
                patch.object(ai_daily, "edit_sources", new_callable=AsyncMock, return_value=[]) as edit:
            picked = catalog(ch(C1), ch(C2))
            failed = Telethon({C1: [telegram(1, START)], C2: [RuntimeError("fixture failure")]})
            degraded = await ai_daily.run_ai_daily(data, picked, failed)
            self.assertEqual(degraded["status"], "degraded")
            self.assertEqual(degraded["reason"], "incomplete_telegram_read")
            edit.assert_not_awaited()
            missing = await ai_daily.run_ai_daily(data, picked, Telethon({C1: [], C2: []}))
            self.assertEqual(missing["reason"], "empty_telegram_read")
            quiet = await ai_daily.run_ai_daily(data, picked, Telethon({C1: [telegram(1, START)], C2: []}))
            self.assertEqual(quiet["status"], "empty")
            self.assertIn("не найдено", quiet["preview"])
            self.assertEqual(list(Path(temporary).glob("*.json")), [])

    async def test_partial_coverage_send_freezes_before_attempt_and_reuses_after_failure(self):
        data = {"mode": "pilot", "window_end": END.isoformat()}
        expected = ai_daily._dedup([story()], {"s0001": source()}, [])
        send = Mock(side_effect=[RuntimeError("interrupted"), ["92"]])
        picked = catalog(*[ch(cid) for cid in (C1, C2, C3, C4, C5)])
        client = Telethon({C1: [telegram(1, START)], C2: [], C3: [], C4: [], C5: [RuntimeError("fault")]})
        with tempfile.TemporaryDirectory() as temporary, patch.object(ai_daily, "STATE_DIR", Path(temporary)), \
                patch.object(ai_daily, "edit_sources", new_callable=AsyncMock, return_value=expected) as edit, \
                patch.object(ai_daily, "_deliver", send), patch.dict("os.environ", {"DIGEST_SUPERGROUP_ID": "-1009999"}):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                await ai_daily.run_ai_daily(data, picked, client)
            frozen = next(Path(temporary).glob("*.json"))
            persisted = json.loads(frozen.read_text())
            self.assertEqual(persisted["status"], "pending")
            self.assertIn("Неполный охват", persisted["chunks"][0])
            self.assertEqual(ai_daily._recent_editions(END, exclude=None)[0][1]["status"], "pending")
            result = await ai_daily.run_ai_daily(data, picked)
            self.assertEqual(result["status"], "confirmed")
            self.assertEqual(result["message_ids"], ["92"])
            again = await ai_daily.run_ai_daily(data, picked)
            self.assertEqual(result, again)
            self.assertEqual(send.call_count, 2)
            edit.assert_awaited_once()
            self.assertEqual(ai_daily._recent_editions(END, exclude=None)[0][1]["stories"], expected)
            self.assertEqual(persisted["chunks"], json.loads(frozen.read_text())["chunks"])


if __name__ == "__main__":
    unittest.main()
