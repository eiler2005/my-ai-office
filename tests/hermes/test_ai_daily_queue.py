from datetime import datetime
import hashlib

import pytest

from benka_integrations import queue
from benka_integrations.job_registry import AI_DAILY_JOB, build


SLOT = "2026-12-10T10:00:00+03:00"
PILOT = {"mode": "pilot", "window_end": "2026-12-09T15:40:00+03:00", "dry_run": "1"}


def _registry(*, enabled=True):
    return build({
        "timezone": "Europe/Moscow", "ai_daily": {"enabled": enabled},
        "telegram": {"enabled": True, "domain": "personal",
                     "slots": [{"time": "10:00", "digest_type": "interval"}]},
    })


@pytest.fixture
def enqueue():
    class Redis:
        def eval(self, script, count, stream, dedupe, ttl, *fields):
            payload = dict(zip(fields[::2], fields[1::2]))
            return stream, dedupe, payload

    config = {"mode": "rehearsal", "data_class": "test", "production_connections": False,
              "enabled_operations": ["enqueue"], **_registry()}
    return lambda slot, fields=None: queue.enqueue(Redis(), config, AI_DAILY_JOB, slot, fields)


def _legacy_data(slot: str, requested_at: str) -> dict:
    key = hashlib.sha256(f"{AI_DAILY_JOB}\0{slot}".encode()).hexdigest()[:24]
    return {"job_type": "ai_daily", "run_id": "hermes-" + key,
            "requested_at": str(int(datetime.fromisoformat(requested_at).timestamp()))}


def test_registry_emits_an_opt_in_job_separate_from_channel_digests():
    assert AI_DAILY_JOB not in _registry(enabled=False)["jobs"]
    assert AI_DAILY_JOB not in _registry(enabled="true")["jobs"]
    jobs = _registry()["jobs"]
    assert jobs["telegram-1000"]["payload"] == {"digest_type": "interval", "slot_hour": 10, "slot_minute": 0}
    assert jobs[AI_DAILY_JOB] == {"schedule": "0 10 * * *", "stream": "ingest:jobs:telegram",
                                  "payload": {"job_type": "ai_daily"},
                                  "allowed_fields": ["mode", "window_end", "dry_run"]}


def test_queue_keeps_actual_slot_and_identity_even_if_processed_much_later(enqueue):
    stream, key, data = enqueue(SLOT)
    assert stream == "ingest:jobs:telegram"
    assert key.startswith("benka:slot:")
    assert data["scheduled_for"] == SLOT
    data["requested_at"] = "0"
    assert queue.ai_daily_request(data) == {"job_type": "ai_daily", "mode": "scheduled",
                                            "window_end": SLOT, "dry_run": False}


@pytest.mark.parametrize("requested_at, slot", [
    ("2026-12-10T10:03:00+03:00", SLOT),
    ("2026-12-10T10:00:00+03:00", "2026-12-09T10:00:00+03:00"),
])
def test_legacy_gateway_recovers_original_slot_from_its_identity(requested_at, slot):
    request = queue.ai_daily_request(_legacy_data(slot, requested_at))
    assert request["window_end"] == slot


@pytest.mark.parametrize("changes", [
    {"scheduled_for": "2026-12-09T10:00:00+03:00"},
    {"window_end": SLOT},
    {"dry_run": "1"},
    {"mode": "scheduled"},
    {"run_id": "not-a-native-slot"},
])
def test_scheduled_inputs_are_bound_to_the_queue_identity(changes):
    data = {"scheduled_for": SLOT, **_legacy_data(SLOT, "2026-12-10T10:03:00+03:00"), **changes}
    with pytest.raises(ValueError):
        queue.ai_daily_request(data)


def test_legacy_gateway_refuses_to_guess_when_no_candidate_matches():
    with pytest.raises(ValueError, match="queue identity"):
        queue.ai_daily_request(_legacy_data(SLOT, "2026-12-12T10:00:01+03:00"))


def test_pilot_gets_its_own_identity_and_explicit_cutoff(enqueue):
    _, manual_key, data = enqueue("manual:operator-request", PILOT)
    _, scheduled_key, _ = enqueue(SLOT)
    assert manual_key != scheduled_key
    assert "scheduled_for" not in data
    assert queue.ai_daily_request(data) == {"job_type": "ai_daily", "mode": "pilot",
                                            "window_end": PILOT["window_end"], "dry_run": True}


@pytest.mark.parametrize("slot, fields", [
    (SLOT, PILOT),
    ("manual:operator-request", {}),
    ("manual:", PILOT),
    ("manual:operator-request", {**PILOT, "topic_id": "999"}),
    ("manual:operator-request", {**PILOT, "scheduled_for": SLOT}),
    ("manual:operator-request", {**PILOT, "dry_run": "False"}),
    ("manual:operator-request", {**PILOT, "window_end": "2026-12-09T15:40:00"}),
    ("2026-12-10T11:00:00+03:00", {}),
    ("2026-12-10T07:00:00+00:00", {}),
])
def test_enqueuing_rejects_noncanonical_slots_and_pilot_overrides(enqueue, slot, fields):
    with pytest.raises(ValueError):
        enqueue(slot, fields)
