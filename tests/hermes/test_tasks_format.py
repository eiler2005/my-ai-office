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
