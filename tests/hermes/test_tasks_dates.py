from datetime import datetime, timedelta

import fakeredis

from benka_integrations import (
    tasks_brief as tb,
    tasks_calendar as cal,
    tasks_telegram as tg,
)


def test_native_schedule_projection_and_confirmed_timestamp():
    client = fakeredis.FakeRedis(decode_responses=True)
    now = datetime(2026, 12, 31, 22, tzinfo=tb.MSK)
    cal.record_slots(
        client,
        [
            {
                "name": cal.NAMES["poll"],
                "enabled": False,
                "schedule": {"expr": "15 9 * * *"},
            },
            {
                "name": cal.NAMES["brief"],
                "enabled": True,
                "schedule": {"expr": "45 10 * * *"},
            },
        ],
        now,
    )
    slots = tb.read(client, "calendar")
    assert cal.next_slot(slots, "poll", now) == "расписание на паузе"
    assert cal.next_slot(slots, "brief", now, after_issue=True) == "01.01 в 10:45"
    assert "не подтверждено" in cal.next_slot(slots, "brief", now + timedelta(days=2))
    cal.record_issue(
        client, "2026-12-30", {"status": "uncertain", "sent_at": "2026-12-30T09:00:00Z"}
    )
    assert not client.zcard(tb.PREFIX + "sent-days")
    cal.record_issue(
        client, "2026-12-30", {"status": "confirmed", "sent_at": "2026-12-30T23:12:30Z"}
    )
    assert cal.last_issue(client, now) == "31.12 в 02:12"


def test_project_acceptance_observation_and_feed_edition_have_separate_clocks():
    client = fakeredis.FakeRedis(decode_responses=True)
    now = datetime(2026, 12, 1, 21, 10, tzinfo=tb.MSK)
    tb.record(
        client,
        "project:book",
        lambda: {
            "authorities": [{"key": "bank", "last_success_at": "2026-12-01T18:05:00Z"}],
            "commitments": [
                {
                    "state": "done",
                    "accepted_at": "2026-11-30T22:17:00Z",
                    "label": "Выпуск",
                    "attention": "Проверить ссылки.",
                }
            ],
            "report_cycle": "Следующая дата ещё не назначена.",
        },
        now,
    )
    tb.record(
        client, "reddit", lambda: {"edition": "2026-11-23T16:21:08Z", "items": [
            {"title": "Разбор кейса", "url": "https://example.test/case", "why": "Измерили время проверки."}
        ]}, now
    )
    text, _ = tg.compose(client, {"projects": {"book": "Книга"}}, now, pitches=[])
    for fact in (
        "Принято 01.12 в 01:17",
        "Проверить ссылки",
        "выпуск 23.11 в 19:21",
        "Измерили время проверки.",
    ):
        assert fact in text
    tb.record(client, "project:book", lambda: 1 / 0, now)
    text, _ = tg.compose(client, {"projects": {"book": "Книга"}}, now, pitches=[])
    assert "свежих статусов нет" in text and "Проверить ссылки" not in text
    assert "данные на 01.12 21:05" in text and "Принято 01.12 в 01:17 · Выпуск" in text
