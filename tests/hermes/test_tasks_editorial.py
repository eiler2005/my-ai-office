import asyncio
import importlib.util
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import fakeredis
import pytest

from benka_integrations import (
    queue,
    tasks_brief as tb,
    tasks_buttons,
    tasks_editorial as desk,
)


def test_shared_bot_installs_only_its_callback_and_keeps_other_plugins(tmp_path):
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "prepare_tasks", root / "scripts/prepare-tasks-brief.py"
    )
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    app = {
        "plugins": {"enabled": ["existing"], "entries": {"existing": {"enabled": True}}}
    }
    files = installer.button_transport(tmp_path, app)
    assert files == installer.button_transport(tmp_path, app)
    assert app["plugins"] == {
        "enabled": ["existing", "benka-tasks-buttons"],
        "entries": {"existing": {"enabled": True}},
    }
    for p, body in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    entry = next(p for p in files if p.name == "__init__.py")
    spec = importlib.util.spec_from_file_location("ingress_buttons", entry)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    factories = []
    plugin.register(SimpleNamespace(register_telegram_handler=factories.append))
    assert factories == [tasks_buttons.register_buttons]


@pytest.fixture
def office(tmp_path, monkeypatch):
    cfg = {
        "target": "telegram:chat:thread",
        "owners": ["owner"],
        "projects": {"one": "Sample"},
    }
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(cfg))
    config = {
        "mode": "rehearsal",
        "domain": "personal",
        "data_class": "test",
        "production_connections": False,
        "enabled_operations": ["tasks_read", "tasks_editorial"],
        "tasks_settings_file": str(path),
    }
    db = fakeredis.FakeRedis(decode_responses=True)
    now = datetime(2026, 12, 1, 9, 30, tzinfo=tb.MSK)
    monkeypatch.setattr(queue, "connection", lambda _: db)
    monkeypatch.setattr(tb, "clock", lambda: now)
    p = {
        "commitments": [{"state": "open", "label": "Review", "due_on": "2026-12-08"}],
        "authorities": [{"key": "bank", "last_success_at": now.isoformat()}],
    }
    tb.record(db, "project:one", lambda: p, now)
    row = {
        "title": "Post from the issue",
        "url": "https://example.org/article",
        "source": "Reddit Radar",
    }
    tb.record(db, "reddit", lambda: {"edition": "2026-11-23", "items": [row]}, now)
    cards = desk.save_edition(
        db, cfg, now, [{"title": "Selected pitch", "url": "https://example.org/pitch"}]
    )
    return db, config, cfg, now, cards


def session(event, **changes):
    return {
        "PLATFORM": "telegram",
        "CHAT_ID": "chat",
        "THREAD_ID": "thread",
        "USER_ID": "owner",
        "MESSAGE_ID": event,
        **changes,
    }.get


def test_issue_choice_scope_dedupe_and_freezing(office):
    db, c, cfg, now, cards = office
    tb.record(db, "reddit", lambda: {"items": []}, now)
    assert cards == desk.save_edition(db, cfg, now, [])
    assert "2026-12-08" in cards["hermes"]["why"]
    tokens = [v for row in desk.buttons(cards, "2026-12-01") for _, v in row]
    assert set(tokens) == {
        "bd:2026-12-01:focus",
        "bd:2026-12-01:pitch1",
        "bd:2026-12-01:reddit1",
    }
    choice = {"op": "select", "card": "reddit1", "day": "2026-12-01"}
    for changed in (
        {"USER_ID": "guest"},
        {"THREAD_ID": "other"},
        {"CHAT_ID": "other"},
        {"MESSAGE_ID": ""},
    ):
        with pytest.raises(PermissionError):
            desk.operate(c, session("cb", **changed), choice, expected_message=42)
    with pytest.raises(PermissionError):
        desk.operate(c, session("cb"), choice, expected_message=42)
    desk.bind_message(db, "2026-12-01", {"message_id": "42", "status": "confirmed"})
    reply, changed = desk.operate(c, session("cb"), choice, expected_message=42)
    assert changed and "Post from the issue" in reply
    assert desk.operate(c, session("cb"), choice, expected_message=42) == (reply, False)
    with pytest.raises(PermissionError):
        desk.operate(
            c, session("later"), {**choice, "day": "2026-12-02"}, expected_message=42
        )


def test_notes_research_and_versioned_private_drafts(office):
    db, c, _, _, _ = office

    def act(n, text):
        return desk.operate(c, session(str(n)), desk.parse(text))

    def tool(**args):
        return desk.author_tool(c, session("turn"), args)

    assert (
        desk.parse(
            "Добавь Reddit: https://reddit.com.evil.example/r/r/comments/abc | Wrong title"
        )["op"]
        == "invalid_link"
    )
    assert (
        desk.parse(
            "Беру Reddit: https://reddit.com/r/abc/comments/aa01/test/ | Личный тест"
        )["op"]
        == "direct"
    )
    assert act(1, "Беру тему 1")[1]
    assert act(2, "Добавь сводку Hermes")[1]
    assert act(3, "Добавь Reddit")[1]
    assert not act(4, "Добавь сводку Hermes")[1]
    assert "ещё одно" in act(5, "Собери HackerNoon")[0]
    assert "Черновик для Telegram" in act(6, "Мой пример: Проверили дату в плане.")[0]
    assert not act(7, "Мой пример: Проверили дату в плане.")[1]
    assert act(8, "Наблюдение: Прочитали дату выпуска источника.")[1]
    ctx = tool(job="tasks-author-context")
    assert len(ctx["observations"]) == 2 and len(ctx["evidence"]) == 3
    assert not ctx["evidence"][1].get("url")
    opts = {
        "job": "tasks-save-draft",
        "medium": "hackernoon",
        "story": ctx["id"],
        "revision": ctx["revision"],
    }
    assert "error" in tool(**opts, body="https://invented.example " * 20)
    body = (
        "The example comes from the owner's actual check. " * 120
    ) + "Last paragraph."
    assert tool(**opts, body=body)["saved"]
    assert "error" in tool(**opts, body=body)
    assert tool(job="tasks-author-context")["hackernoon_draft"] == body
    assert "HackerNoon 2" in act(9, "Собери HackerNoon")[0]
    assert "Last paragraph." in act(10, "HackerNoon 2")[0]
    assert act(11, "Наблюдение: Новая проверка после написания разбора.")[1]
    assert tool(job="tasks-author-context")["hackernoon_draft"] == body
    assert "Материалы для HackerNoon" in act(12, "Собери HackerNoon")[0]
    with pytest.raises(PermissionError):
        desk.author_tool(
            c,
            session("another", THREAD_ID="elsewhere"),
            {"job": "tasks-author-context"},
        )


def test_native_button_limits_updates_to_its_edition_and_topic(office, monkeypatch):
    db, c, _, _, _ = office
    monkeypatch.setattr(tasks_buttons, "load_manifest", lambda _: c)
    desk.bind_message(db, "2026-12-01", {"message_id": "42", "status": "confirmed"})
    msg = SimpleNamespace(
        chat=SimpleNamespace(id="chat"),
        message_thread_id="thread",
        message_id=42,
        from_user=SimpleNamespace(id=1),
        reply_text=AsyncMock(),
    )
    q = SimpleNamespace(
        data="bd:2026-12-01:pitch1",
        id="query",
        from_user=SimpleNamespace(id="owner"),
        message=msg,
        answer=AsyncMock(),
    )
    update = SimpleNamespace(callback_query=q)
    context = SimpleNamespace(bot=SimpleNamespace(id=1))
    asyncio.run(tasks_buttons.on_pick(update, context))
    asyncio.run(tasks_buttons.on_pick(update, context))
    assert msg.reply_text.await_count == 1 and q.answer.await_count == 2
    q.from_user.id = "stranger"
    asyncio.run(tasks_buttons.on_pick(update, context))
    assert q.answer.await_args.kwargs["show_alert"] and msg.reply_text.await_count == 1


def test_longread_combines_selected_earlier_material_and_keeps_provenance(office):
    _, config, _, _, _ = office

    def say(n, text):
        return desk.operate(config, session(str(n)), desk.parse(text))

    say(1, "Беру тему 1")
    say(2, "Мой пример: Пример из первого поста")
    say(3, "Беру Reddit")
    say(4, "Мой пример: Пример из второго поста")
    assert "2. Post from the issue" in say(5, "Мои темы")[0]
    assert say(6, "Открой материал 1")[1]
    assert say(7, "Добавь материал 2")[1]
    assert not say(8, "Добавь материал 2")[1]
    ctx = desk.author_tool(config, session("model"), {"job": "tasks-author-context"})
    assert len(ctx["observations"]) == 2 and ctx["observations"][1]["from_story"]
    assert (
        len(ctx["evidence"]) == 2
        and "Материалы для HackerNoon" in say(9, "Собери HackerNoon")[0]
    )


def test_author_example_enters_native_writing_turn_after_durable_save(
    office, monkeypatch
):
    from benka_integrations import tasks_chat

    _, config, _, _, _ = office
    monkeypatch.setattr(tasks_chat, "load_manifest", lambda path: config)
    ctx = SimpleNamespace(
        get_config={"surfaces": {"thread": "tasks"}, "manifest_path": "fixture"}.get
    )
    handle = tasks_chat.admission_hook(ctx)

    def message(event, text):
        return handle(
            platform="telegram",
            source={
                "platform": "telegram",
                "thread_id": "thread",
                "user_id": "owner",
                "chat_id": "chat",
            },
            message_id=str(event),
            text=text,
        )

    assert message(10, "Беру тему 1")["action"] == "handled"
    assert message(11, "Мой пример: Проверили реальную карточку.") is None
    assert (
        desk.author_tool(config, session("native"), {"job": "tasks-author-context"})[
            "observations"
        ][0]["text"]
        == "Проверили реальную карточку."
    )
    assert (
        "Черновик" in message(11, "Мой пример: Проверили реальную карточку.")["reply"]
    )
    assert "ещё одно" in message(12, "Собери HackerNoon")["reply"]
    before = desk.author_tool(
        config, session("native"), {"job": "tasks-author-context"}
    )["draft"]
    assert (
        "сохранено для HackerNoon"
        in message(13, "Наблюдение: Сверили ещё и время доставки.")["reply"]
    )
    assert (
        desk.author_tool(config, session("native"), {"job": "tasks-author-context"})[
            "draft"
        ]
        == before
    )
    assert message(14, "Собери HackerNoon") is None
