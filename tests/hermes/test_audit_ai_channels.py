import importlib.util
from datetime import date
from pathlib import Path


path = Path(__file__).resolve().parents[2] / "scripts" / "audit-ai-channels.py"
spec = importlib.util.spec_from_file_location("audit_ai_channels", path)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_scope_and_catalog_only_distinction():
    catalog = {"folders": [
        {"channels": [{"id": -1001234567890, "name": "In scope", "status": "in-scope"}]},
        {"channels": [{"id": 1234567890, "name": "Duplicate", "status": "in-scope"},
                      {"id": 123, "name": "Stale", "status": "in-scope"}]},
    ]}
    api = [{"id": 1234567890, "name": "Current", "status": "read",
            "posts": [{"path": "https://t.me/current/42", "date": "2026-12-01", "text": "Text"}]},
           {"id": 456, "name": "Private", "status": "excluded",
            "posts": [{"id": 1, "date": "2026-12-01", "text": "Must not surface"}]}]
    rows, counts = audit.load_export(api, catalog)
    assert [r["scope"] for r in rows] == ["approved", "excluded", "catalog-only"]
    assert counts["scope_duplicates"] == 1
    assert rows[0]["posts"][0]["id"] == 42
    assert rows[1]["posts"] == []


def test_footer_is_not_evidence_and_geography_not_language():
    posts = [
        {"id": i, "date": "2026-12-06", "text": topic + "\nChatGPT Read our sister channel"}
        for i, topic in enumerate(["Последние новости экономики", "Культура в большом городе",
                                   "Новые правила для транспорта", "Праздники и события выходных",
                                   "Литература для длинных вечеров"])
    ]
    row = audit.classify({"name": "Новости", "posts": posts}, date(2026, 12, 9))
    assert row["n"] == 5
    assert row["m"] == 0
    assert row["status"] == "no-evidence"
    assert row["geo"] == "uncertain"

    ai_posts = [
        {"id": i, "date": "2026-12-06", "text": topic}
        for i, topic in enumerate(["LLM от Anthropic и OpenAI", "Анонс новых моделей Google Gemini",
                                   "ИИ-бенчмарки Claude и ChatGPT"])
    ]
    row = audit.classify({"name": "Новости ИИ", "posts": ai_posts}, date(2026, 12, 9))
    assert row["status"] == "dedicated"
    assert row["geo"] == "international"


def test_private_post_link_uses_bare_channel_id():
    row = {"id": audit.channel_id(1234)}
    assert audit.post_link(row, {"id": 42, "date": "2026-12-06"}) == (
        "[→ 06.12](https://t.me/c/1234/42)"
    )


def test_post_day_uses_moscow_timezone():
    assert audit.msk_day("2026-12-08T22:00:00+00:00") == "2026-12-09"


def test_sustained_historical_ai_does_not_change_recent_status():
    posts = [
        {"id": i, "date": day, "text": topic}
        for i, (day, topic) in enumerate([
            ("2026-10-25", "Новые исследования Anthropic про LLM"),
            ("2026-10-22", "Анонс новых моделей Google Gemini"),
            ("2026-10-15", "Новые ИИ-бенчмарки Claude и ChatGPT"),
            ("2026-10-11", "ИИ-агенты на технологиях OpenAI"),
        ])
    ]
    row = audit.classify({"name": "Научный журнал", "posts": posts}, date(2026, 12, 9))
    historical = audit.historical(row)
    assert row["status"] == "insufficient"
    assert historical["history_status"] == "dedicated"
    assert historical["history_geo"] == "international"
    assert audit.historical({**row, "history_status": "unconfirmed"}) is None


def test_one_batch_of_stale_posts_does_not_qualify_for_watchlist():
    old = [
        {"id": i, "date": "2026-10-25", "text": f"Новости искусственного интеллекта, день {i}."}
        for i in range(5)
    ]
    row = audit.classify({"name": "Даже если ИИ в названии", "posts": old}, date(2026, 12, 9))
    assert audit.historical(row) is None
