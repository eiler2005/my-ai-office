import json
from datetime import datetime
from types import SimpleNamespace

import fakeredis

from benka_integrations import (
    delivery,
    tasks_brief as tb,
    tasks_chat,
    tasks_telegram as tg,
)


def test_admitted_question_reads_a_single_bank_and_rejects_another_route(
    monkeypatch, tmp_path
):
    now = datetime(2026, 12, 1, 21, tzinfo=tb.MSK)
    monkeypatch.setattr(tb, "clock", lambda: now)
    client = fakeredis.FakeRedis(decode_responses=True)
    from benka_integrations import queue

    monkeypatch.setattr(queue, "connection", lambda config: client)
    path = tmp_path / "manifest.json"
    cfg_file = tmp_path / "settings.json"
    cfg_file.write_text(
        json.dumps(
            {
                "projects": {"career-copilot": "Career Copilot"},
                "target": "telegram:chat:thread",
                "owners": ["owner"],
            }
        )
    )
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "domain": "personal",
                "mode": "rehearsal",
                "enabled_operations": ["tasks_read"],
                "data_class": "test",
                "production_connections": False,
                "tasks_settings_file": str(cfg_file),
            }
        )
    )
    tb.record(
        client,
        "project:career-copilot",
        lambda: {
            "authorities": [{"key": "bank", "last_success_at": now.isoformat()}],
            "commitments": [
                {"state": "open", "due_on": "2026-12-08", "label": "Сверка вакансий"}
            ],
        },
        now,
    )
    ctx = SimpleNamespace(
        get_config={"surfaces": {"thread": "tasks"}, "manifest_path": str(path)}.get
    )
    handle = tasks_chat.admission_hook(ctx)
    source = {
        "platform": "telegram",
        "chat_id": "chat",
        "user_id": "owner",
        "thread_id": "thread",
    }
    event = {
        "message_id": "100",
        "platform": "telegram",
        "source": source,
        "text": "Бенька, что по срокам в Career Copilot?",
    }
    result = handle(**event)
    assert (
        result["action"] == "handled"
        and "8 декабря" in result["reply"]
        and "вакансий" in result["reply"]
    )
    for field in ("chat_id", "user_id", "thread_id"):
        assert not handle(**{**event, "source": {**source, field: "other"}})
    assert not handle(
        **{**event, "text": "Сохрани ссылку про сроки проекта https://example.org"}
    )
    assert not handle(**{**event, "text": "Что по срокам в неизвестном проекте?"})


def test_format_edit_reuses_actual_message_and_freezes_the_same_ideas(monkeypatch):
    cfg = {"projects": {}, "target": "telegram:chat:thread"}
    config = {
        "mode": "rehearsal",
        "data_class": "test",
        "production_connections": False,
        "enabled_operations": ["send"],
        "delivery_targets": [cfg["target"]],
    }
    monkeypatch.setattr(tb, "settings", lambda _: cfg)
    now = datetime(2026, 12, 1, 21, tzinfo=tb.MSK)
    client = fakeredis.FakeRedis(decode_responses=True)
    key = tb.PREFIX + "brief:2026-12-01"
    idea = {
        "title": "A < B & C",
        "url": "https://example.org/a",
        "source": "Редакция",
        "action": "Проверить.",
    }
    frozen = {"target": cfg["target"], "text": "v1", "pitches": [idea]}
    client.set(key, tb.dumps(frozen))
    client.set(
        delivery._journal_key(key),
        tb.dumps({"status": "confirmed", "message_id": "35", "target": cfg["target"]}),
    )
    called = []

    def transmit(target, markup, *, edit, buttons=None):
        called.append((target, markup, edit))
        return {
            "message_id": edit,
            "entities": ["bold", "text_link"],
            "previews_disabled": True,
        }

    monkeypatch.setattr(tg, "transmit", transmit)
    first = tb.revise_today(client, config, now)
    assert tb.revise_today(client, config, now) == first
    assert (
        len(called) == 1 and called[0][2] == "35" and "A &lt; B &amp; C" in called[0][1]
    )
    assert first["previews_disabled"] and json.loads(client.get(key)) == frozen


def test_message_budget_preserves_complete_html_and_source_escaping():
    from xml.etree import ElementTree

    cfg = {"projects": {str(i): "Проект " + str(i) for i in range(10)}}
    now = datetime(2026, 12, 1, 21, tzinfo=tb.MSK)
    client = fakeredis.FakeRedis(decode_responses=True)
    for k in cfg["projects"]:
        tb.record(
            client,
            "project:" + k,
            lambda: {
                "authorities": [{"key": "bank", "last_success_at": now.isoformat()}],
                "commitments": [
                    {"state": "done", "label": "🎯" * 110},
                    {"state": "done", "label": "X" * 115},
                ],
            },
            now,
        )
    text, _ = tg.compose(
        client,
        cfg,
        now,
        pitches=[{"title": "<a>" + "🎯" * 130, "url": "https://example.org/a?a=1&b=2"}]
        * 2,
    )
    assert tg.units(text) <= 4000 and "&lt;a&gt;" in text
    ElementTree.fromstring(
        "<sample>"
        + text.replace("blockquote expandable>", "blockquote expandable='true'>")
        + "</sample>"
    )


def test_daily_changes_and_findings_use_prior_confirmed_issue():
    from datetime import timedelta
    from benka_integrations import tasks_calendar, tasks_editorial as desk

    client = fakeredis.FakeRedis(decode_responses=True)
    now = datetime(2026, 12, 9, 9, 30, tzinfo=tb.MSK)
    yesterday = now - timedelta(days=1)
    cfg = {"projects": {"book": "Книга"}}
    old = {"state": "open", "id": "review", "label": "Проверить макет", "due_on": "2026-12-10"}
    client.set(tb.PREFIX + "brief:2026-12-08", tb.dumps({"projects": {"book": {
        "status": {"label": "В работе"}, "commitments": [old]}}}))
    items = [{"url": "https://example.org/a", "title": "Старая тема"},
             {"url": "https://example.org/b", "title": "Новая тема", "why": "Разобран конкретный сбой."}]
    client.set(desk.PREFIX + "edition:2026-12-08", tb.dumps({"last301": {
        **items[0], "edition": yesterday.isoformat()}}))
    tasks_calendar.record_issue(client, "2026-12-08", {"status": "confirmed", "sent_at": yesterday.isoformat()})
    tb.record(client, "project:book", lambda: {"authorities": [
        {"key": "bank", "last_success_at": now.isoformat()}], "status": {"label": "В работе"},
        "commitments": [dict(old, due_on="2026-12-11")]}, now)
    tb.record(client, "last30", lambda: {"edition": now.isoformat(), "items": items}, now)
    text, _ = tg.compose(client, cfg, now, pitches=[])
    assert "Книга</b> — В работе" in text and "перенесли с 10 декабря на 11 декабря" in text
    assert "11 декабря" in text and "Разобран конкретный сбой" in text
    assert "Старая тема" not in text
    assert desk.save_edition(client, cfg, now, [])["last301"]["url"] == items[1]["url"]


def test_project_explains_simultaneous_changes_and_keeps_actions_distinct():
    now = datetime(2026, 12, 9, 9, 15, tzinfo=tb.MSK)
    review = {"id": "review", "state": "open", "label": "Проверка макета", "due_on": "2026-12-10"}
    edit = {"id": "edit", "state": "open", "label": "Передать макет редактору", "due_on": "2026-12-11"}
    prior = {"status": {"label": "Подготовка"}, "commitments": [review, edit]}
    current = {
        "status": {"label": "Редактура"}, "next_action": {"label": "Назначить встречу с редактором"},
        "commitments": [
            dict(review, state="done", accepted_at=now.isoformat(), result_label="Макет принят",
                 attention="Две схемы требуют правки"),
            dict(edit, due_on="2026-12-12"),
        ],
    }
    fresh = tg.project_line(("book", "Книга", current, now, True), prior, today="2026-12-09")
    for detail in ("Подготовка → Редактура", "Макет принят", "с 11 декабря на 12 декабря",
                   "Две схемы требуют правки", "Назначить встречу с редактором"):
        assert detail in fresh
    old = tg.project_line(("book", "Книга", current, now, False), prior, today="2026-12-15")
    assert "данные на 09.12 09:15" in old and "Макет принят" in old
    assert "перенесли" not in old and "срок прошёл" not in old


def test_extended_finding_keeps_its_source_summary_action_and_publication_date():
    now = datetime(2026, 12, 9, 9, 30, tzinfo=tb.MSK)
    note = "В исследовании отдельно оценили ответы в сложных ситуациях. " * 3 + "Проверяли два редактора."
    idea = tb.sources.candidate("Как проверяли ответы", "https://example.test/report", source="Редакция",
                                when="2026-12-07", why=note, action="Сопоставить результаты с пилотом.")
    text, _ = tg.compose(fakeredis.FakeRedis(decode_responses=True), {"projects": {}}, now, pitches=[idea])
    assert "Проверяли два редактора." in text
    assert "Сопоставить результаты с пилотом." in text
    assert "07.12.2026" in text and 'href="https://example.test/report"' in text
