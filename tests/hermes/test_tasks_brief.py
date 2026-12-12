import json
from datetime import datetime, timedelta

import fakeredis
import pytest

from benka_integrations import tasks_brief as tb, tasks_sources as sources
from benka_integrations.job_registry import build


def test_registry_and_quiet_duplicate_delivery(monkeypatch, tmp_path):
    registry = build({"timezone": "Europe/Moscow", "tasks_brief": {"enabled": True}})
    assert [v["schedule"] for v in registry["jobs"].values()] == ["15 9 * * *", "30 9 * * *"]
    assert len({v["stream"] for v in registry["jobs"].values()}) == 2
    client = fakeredis.FakeRedis(decode_responses=True)
    cfg = {"projects": {"sample": "Sample"}, "target": "telegram:demo:tasks"}
    now = datetime(2026, 12, 1, 9, 30, tzinfo=tb.MSK)
    p = {"key": "sample", "authorities": [{"key":"bank","result":"ok","last_success_at":now.isoformat()}],
         "commitments": [{"label":"Review","due_on":"2026-12-01","state":"open","period":"2026-W49"}]}
    tb.record(client,"project:sample",lambda:p,now)
    config = {"mode": "rehearsal", "data_class":"test", "production_connections":False,
              "enabled_operations":["send"], "delivery_targets":[cfg["target"]]}
    calls = []
    def transmit(target, text, *, buttons=None):
        calls.append(text)
        return {"message_id": "42", "entities": ["bold"], "previews_disabled": True}
    monkeypatch.setattr(tb.tasks_telegram,"transmit",transmit)
    tb.deliver(client, config, cfg, {}, now)
    tb.deliver(client, config, cfg, {}, now)
    assert len(calls) == 1 and "В работе · Review · срок 1 декабря" in calls[0]
    assert "Следующая сверка" not in calls[0]
    tomorrow = now + timedelta(days=1)
    tb.deliver(client, config, cfg, {}, tomorrow)
    assert len(calls) == 2 and "свежих статусов нет" in calls[1]
    assert "На тот момент в работе · Review" in calls[1] and "срок прошёл" not in calls[1]
    p["authorities"][0]["last_success_at"] = tomorrow.isoformat()
    tb.record(client,"project:sample",lambda:p,tomorrow)
    assert "Просрочено 1" in tb.project_text(client,cfg,"sample",tomorrow)
    assert tb.deliver(client,config,cfg,{"scheduled_for":now.isoformat()},tomorrow)["skipped"] == "past_slot"


def test_source_scope_dedup_and_editorial_dates(monkeypatch, tmp_path):
    now = datetime(2026,12,1,9,15,tzinfo=tb.MSK)
    client = fakeredis.FakeRedis(decode_responses=True)
    cfg={"projects":{"first":"One","other":"Two"}}
    def failed(*args): raise TimeoutError
    monkeypatch.setattr(sources,"radar",failed)
    tb.collect(client,cfg,"first",now)
    assert tb.read(client,"project:first")["error"] and not tb.read(client,"project:other")
    one=sources.candidate("A meaningful engineering story","https://example.test/a?utm_source=x",source="Reddit")
    two=sources.candidate("A meaningful engineering story","https://example.test/b",source="Last30")
    assert sources.distinct([one,two]) == [one]
    file=tmp_path/"edit.json"
    file.write_text(json.dumps({"reviewed_on":"2026-11-28","pitches":[{"state":"selected",
      "since":"2026-11-20","through":"2026-11-30"}],"plans":[]}))
    assert not sources.editorial({"editorial_file":str(file)},"2026-12-01")["items"]


def test_chat_route_cannot_be_chosen_by_prompt(tmp_path):
    file=tmp_path/"settings.json"
    file.write_text(json.dumps({"projects":{"one":"One"},"target":"telegram:chat:thread","owners":["owner"]}))
    cfg={"mode":"rehearsal","data_class":"test","production_connections":False,
         "enabled_operations":["tasks_read"],"domain":"personal","tasks_settings_file":str(file)}
    with pytest.raises(PermissionError):
        tb.from_chat(cfg,{"job":"tasks-status"},{"PLATFORM":"telegram","CHAT_ID":"chat","THREAD_ID":"another",
                     "USER_ID":"owner","MESSAGE_ID":"1"}.get)


def test_daily_pitch_needs_recent_evidence_and_selected_subject_and_source():
    policy = {"research_domains":["example.org"],"research_terms":["agent"],"earliest":"2026-11-17"}
    row = sources.candidate("Agent project", "https://research.example.org/paper",
                            source="Reddit", when="Mon, 16 Nov 2026 10:00:00 GMT")
    assert row["date"] == "2026-11-16" and not sources.pitchable(row,policy,"2026-12-01")
    assert sources.pitchable({**row,"date":"2026-12-01"},policy,"2026-12-01")
    assert not sources.pitchable({**row,"date":"","url":"https://example.org.invalid/x"},policy,"2026-12-01")


def test_reddit_discussions_are_selected_from_the_tasks_poll(monkeypatch, tmp_path):
    now = datetime(2026, 12, 12, 9, 15, tzinfo=tb.MSK)
    client = fakeredis.FakeRedis(decode_responses=True)
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"reviewed_on": "2026-12-12", "research_terms": ["compact", "review"]}))
    cfg = {"projects": {}, "reddit_url": "https://compass.example.test", "editorial_file": str(queue)}
    original = "https://www.reddit.com/r/ClaudeAI/comments/abc/a_post"
    row = {"title": "After I compact the agent's context", "discussion_url": original,
           "subreddit": "ClaudeAI", "published_at": "2026-12-11T12:00:00Z"}
    old = {**row, "title": "How do you review agent work?", "discussion_url": "https://redd.it/xyz",
           "published_at": "2026-11-17T12:00:00Z"}

    def response(url, *, timeout):
        if url.endswith("/summary"):
            return {"signal_release_id": "release_1"}
        if "/reddit-pulse?" in url:
            assert "signal_release=release_1" in url
            return {"signal_release_id": "release_1", "items": [old, row]}
        if "/news?" in url:
            return {"publication_id": "publication_1", "items": [
                {**row, "provider": "reddit", "discussion_url": "https://redd.it/abc"}]}
        if "/runs?" in url:
            return [{"profile": "broad", "status": "complete", "snapshot_date": "2026-12-11",
                     "run_id": "2026-12-11:broad"}]
        if "/source-health?" in url:
            return [{"source_id": "reddit", "provider": "reddit", "status": "empty", "count": 0}]
        pytest.fail(f"Unexpected URL {url}")

    monkeypatch.setattr(sources, "read_json", response)
    monkeypatch.setattr(sources, "radar", lambda *args: [])
    monkeypatch.setattr(sources, "reddit", lambda cfg: {"items": []})
    tb.collect(client, cfg, "", now)
    assert tb.read(client, "reddit_pulse")["data"]["edition"] == "2026-12-11"
    heading, items = tb.stories(client, now, "reddit")
    assert "Сбор Reddit за 2026-12-11 · пусто" in heading
    assert [item["url"] for item in items] == [
        "https://www.reddit.com/comments/abc", "https://www.reddit.com/comments/xyz"]
    _, pitches = tb.stories(client, now, "daily")
    assert len(pitches) == 1 and pitches[0]["url"] == items[0]["url"] and pitches[0]["action"]
    from benka_integrations import tasks_editorial as desk
    cards = desk.save_edition(client, cfg, now, pitches, rows=[])
    text, _ = tb.tasks_telegram.compose(client, cfg, now, pitches=pitches, rows=[], cards=cards)
    assert "Reddit Pulse" in text and "Для нас" in text and items[0]["url"] in text
    assert any("bd:2026-12-12:pitch1" == choice[1] for group in desk.buttons(cards, "2026-12-12")
               for choice in group)
    monday = now.replace(hour=0, minute=0) - timedelta(days=now.weekday())
    client.zadd(tb.PREFIX + "sent-days", {monday.date().isoformat(): monday.timestamp()})
    client.set(tb.PREFIX + "list:" + monday.date().isoformat(), tb.dumps({"pitches": [pitches[0]] * 2}))
    assert not tb.stories(client, now, "daily")[1]
    assert not tb.stories(client, now + timedelta(days=8), "ideas")[1]


def test_reddit_snapshot_separates_collection_day_from_post_date(tmp_path):
    folder = tmp_path / "2026-12-11"
    folder.mkdir()
    row = {"snapshot_date": "2026-12-11", "title": "Where did my handoff go?",
           "permalink": "/r/ClaudeAI/comments/abc/topic/", "created_utc": "2026-12-07T12:00:00Z",
           "subreddit": "ClaudeAI", "num_comments": 42}
    file = folder / "posts.jsonl"
    file.write_text(json.dumps(row) + "\n")
    edition = sources.reddit_snapshot(tmp_path, "2026-12-12")
    assert edition["id"] == "2026-12-11"
    assert edition["edition"] == edition["items"][0]["date"] == "2026-12-07"
    file.write_text(json.dumps({**row, "snapshot_date": "2026-12-10"}))
    with pytest.raises(ValueError, match="date mismatch"):
        sources.reddit_snapshot(tmp_path, "2026-12-12")
