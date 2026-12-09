"""Exercise the Monday handoff that once left healthy cron jobs with missing digests.

Use the native Hermes store, Benka's generated cron scripts and synthetic Redis.
The source files model both mailboxes and a Signals installation using external rules.
"""
from datetime import datetime
import json
import runpy

from fakeredis import FakeRedis
import pytest

from benka_integrations import queue, schedules
from benka_integrations.production import _schedule_manifest


@pytest.fixture
def monday_store(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.delenv("HERMES_TIMEZONE", raising=False)
    (home / "config.yaml").write_text("timezone: Europe/Moscow\n")
    from cron import jobs as native

    source = tmp_path / "source"
    files = {
        "config/agentmail/personal.json": {"schedule_slots": ["08:00"], "digest_types": {"08:00": "morning"}},
        "config/agentmail/work.json": {"schedule_slots": ["08:30"], "digest_types": {"08:30": "morning"}},
        "config/telethon/config.json": {"schedule_slots": ["08:00"], "digest_types": {"08": "morning"}},
        "config/signals/config.json": {"rule_files": ["rules/*.json"],
                                       "last30days": {"enabled": True, "preset_id": "research"}},
        "integrations/signals/rules/watch.json": {"rule_sets": [
            {"id": "watch", "enabled": True}, {"id": "retired", "enabled": False}]},
    }
    for relative, content in files.items():
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content))
    manifest_path = tmp_path / "manifest.json"
    config = _schedule_manifest(source, "unused-in-rehearsal")
    config["_manifest_path"] = str(manifest_path)
    with native.use_cron_store(home):
        schedules.sync(config, home)
        before = native.list_jobs(include_disabled=True)
        schedules.sync(config, home)
        after = native.list_jobs(include_disabled=True)
        assert sorted((j["name"], j["id"]) for j in before) == sorted((j["name"], j["id"]) for j in after)
        assert len(after) == len(config["jobs"])
        assert all(not job["enabled"] and job["no_agent"] for job in after)
        assert "signals-retired" not in config["jobs"]

        # Execute generated scripts only against the synthetic queue.
        connection_file = tmp_path / "connection.json"
        connection_file.write_text(json.dumps({"redis_url": "redis://unused.invalid"}))
        config.update(mode="rehearsal", data_class="test", production_connections=False,
                      enabled_operations=["enqueue"], cron_connection_file=str(connection_file))
        manifest_path.write_text(json.dumps(config))
        redis = FakeRedis(decode_responses=True)
        monkeypatch.setattr(queue, "connection", lambda manifest: redis)
        monkeypatch.setenv("REDIS_URL", "")
        yield home, {job["name"]: job for job in after}, redis


@pytest.mark.parametrize(("job_name", "previous_utc", "monday_time", "stream", "payload"), [
    ("telegram-0800", "2026-12-06T05:00:00Z", "08:00", "ingest:jobs:telegram",
     {"digest_type": "morning", "slot_hour": "8", "slot_minute": "0"}),
    ("personal-email-0800", "2026-12-06T05:00:00Z", "08:00", "ingest:jobs:email:personal",
     {"digest_type": "morning", "job_type": "digest"}),
    ("work-email-0830", "2026-12-06T05:30:00Z", "08:30", "ingest:jobs:email:work",
     {"digest_type": "morning", "job_type": "digest"}),
    ("signals-watch", "2026-12-06T20:55:00Z", "00:00", "ingest:jobs:signals", {"ruleset_id": "watch"}),
    ("last30days-research", "2026-12-06T04:00:00Z", "07:00", "ingest:jobs:last30days",
     {"preset_id": "research"}),
])
def test_native_monday_slot_enqueues_the_reviewed_payload_once(
        monday_store, monkeypatch, job_name, previous_utc, monday_time, stream, payload):
    from cron.jobs import compute_next_run

    home, installed, redis = monday_store
    job = installed["benka-" + job_name]
    assert job["deliver"] == job["failure_deliver"] == "local"
    due = datetime.fromisoformat("2026-12-07T" + monday_time + ":00+03:00")
    assert compute_next_run(job["schedule"], previous_utc, timezone=job.get("timezone")) == due.isoformat()

    class LateTick(datetime):
        @classmethod
        def now(cls, tz=None):
            return due.replace(second=45).astimezone(tz)

    monkeypatch.setattr(schedules, "datetime", LateTick)
    script = home / "scripts" / job["script"]
    runpy.run_path(str(script))
    runpy.run_path(str(script))
    (_, message), = redis.xrange(stream)
    assert payload.items() <= message.items()
    assert message["run_id"].startswith("hermes-")
