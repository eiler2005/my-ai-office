"""What a queued job is allowed to do, and what its log is allowed to reveal.

`pipelines.execute` is the hinge between the queue and the business algorithms:
it decides which permission the job needs, then runs it in a child process whose
entire output goes to a private log. Two properties matter and neither was
tested. The permission is derived from the job, so a mis-derivation would let a
job run under a permission the operator never granted. And the log is the only
place the child's output lands, so its name and mode are what keep one domain's
runtime output out of reach.
"""
import hashlib
import io
import json
import subprocess
from types import SimpleNamespace

import pytest

from benka_integrations import pipelines

CHILD_OUTPUT_MARKER = "synthetic-child-output-marker"


@pytest.fixture
def config(tmp_path):
    return {"schema": 1, "mode": "rehearsal", "domain": "sandbox", "data_class": "test",
            "production_connections": False,
            "enabled_operations": ["poll", "index", "wiki_write"],
            "private_log_root": str(tmp_path / "worker-logs"),
            "worker": {"pipeline": "email", "stream": "ingest:jobs:email", "group": "email-workers"}}


@pytest.fixture
def ran(monkeypatch):
    """Record the child invocation instead of spawning one."""
    calls = []

    def fake_run(argv, **kwargs):
        calls.append({"argv": argv, **kwargs})
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(pipelines.subprocess, "run", fake_run)
    return calls


@pytest.mark.parametrize("pipeline, data, expected", [
    ("email", {}, "poll"),
    ("telegram", {}, "poll"),
    ("signals", {}, "poll"),
    ("last30days", {}, "poll"),
    ("rag", {"action": "wiki-write"}, "wiki_write"),
    ("maintenance", {"action": "wiki-index"}, "wiki_write"),
    ("rag", {}, "index"),
    ("maintenance", {"action": "weekly"}, "index"),
])
def test_the_required_permission_is_derived_from_the_job(config, ran, monkeypatch,
                                                         pipeline, data, expected):
    """A job must not be able to pick a weaker permission than its work needs."""
    asked = []
    monkeypatch.setattr(pipelines, "require_active", lambda cfg, operation: asked.append(operation))
    config["worker"]["pipeline"] = pipeline
    pipelines.execute(config, {"run_id": "r1", **data})
    assert asked == [expected]


def test_an_action_named_like_a_wiki_write_does_not_widen_a_service_pipeline(config, ran, monkeypatch):
    """A publishing pipeline stays on `poll` whatever the payload claims."""
    asked = []
    monkeypatch.setattr(pipelines, "require_active", lambda cfg, operation: asked.append(operation))
    pipelines.execute(config, {"run_id": "r1", "action": "wiki-write"})
    assert asked == ["poll"], "the pipeline name decides, not attacker-controlled payload"


def test_standby_runs_no_pipeline(config, ran):
    config["mode"] = "standby"
    with pytest.raises(PermissionError):
        pipelines.execute(config, {"run_id": "r1"})
    assert not ran, "the child must not be spawned once the gate has refused"


def test_a_disabled_operation_runs_no_pipeline(config, ran):
    config["enabled_operations"] = ["index"]
    with pytest.raises(PermissionError, match="Operation is disabled: poll"):
        pipelines.execute(config, {"run_id": "r1"})
    assert not ran


def test_the_log_directory_is_not_readable_by_others(config, ran, tmp_path):
    pipelines.execute(config, {"run_id": "r1"})
    mode = (tmp_path / "worker-logs").stat().st_mode & 0o777
    assert mode & 0o077 == 0, f"worker logs are private runtime output, got {mode:o}"


def test_the_log_file_is_owner_only(config, ran, tmp_path):
    pipelines.execute(config, {"run_id": "r1"})
    log, = (tmp_path / "worker-logs").iterdir()
    assert log.stat().st_mode & 0o777 == 0o600


def test_the_log_is_named_by_hash_so_a_listing_reveals_no_run_id(config, ran, tmp_path):
    """A directory listing is readable without opening a file; keep it opaque."""
    pipelines.execute(config, {"run_id": "mailbox-denis-personal-2026-09-07"})
    log, = (tmp_path / "worker-logs").iterdir()
    assert log.name == hashlib.sha256(b"mailbox-denis-personal-2026-09-07").hexdigest() + ".log"
    assert "denis" not in log.name and "mailbox" not in log.name


def test_a_missing_run_id_does_not_collide_with_a_real_one(config, ran, tmp_path):
    pipelines.execute(config, {})
    log, = (tmp_path / "worker-logs").iterdir()
    assert log.name == hashlib.sha256(b"missing").hexdigest() + ".log"


def test_the_job_reaches_the_child_on_stdin(config, ran):
    pipelines.execute(config, {"run_id": "r1", "job_type": "digest"})
    call, = ran
    assert call["argv"][-3:] == ["-m", "benka_integrations.pipelines", "email"]
    assert json.loads(call["input"]) == {"run_id": "r1", "job_type": "digest"}


def test_the_child_output_goes_to_the_log_not_a_pipe(config, ran, tmp_path):
    """Both streams must land in the private log, so neither can be captured upstream."""
    pipelines.execute(config, {"run_id": "r1"})
    call, = ran
    log, = (tmp_path / "worker-logs").iterdir()
    assert call["stdout"] is call["stderr"], "one handle, so interleaving is preserved"
    assert call["stdout"].name == str(log)


def test_a_pipeline_run_cannot_hang_forever(config, ran):
    pipelines.execute(config, {"run_id": "r1"})
    assert ran[0]["timeout"] == 5400


def test_a_failing_pipeline_raises_without_quoting_the_child(config, monkeypatch):
    """The child's output may hold mail bodies or credentials; it stays in the log."""
    def failing_run(argv, **kwargs):
        kwargs["stdout"].write(CHILD_OUTPUT_MARKER)
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(pipelines.subprocess, "run", failing_run)
    with pytest.raises(RuntimeError) as raised:
        pipelines.execute(config, {"run_id": "r1"})
    assert CHILD_OUTPUT_MARKER not in str(raised.value)
    assert "inspect private runtime logs" in str(raised.value)


def test_a_successful_run_reports_success(config, ran):
    assert pipelines.execute(config, {"run_id": "r1"}) == {"ok": True}


@pytest.mark.parametrize("dry_run, operation", [("0", "send"), ("1", "poll")])
def test_ai_daily_requires_send_except_for_an_explicit_preview(config, ran, monkeypatch, dry_run, operation):
    asked = []
    monkeypatch.setattr(pipelines, "require_active", lambda cfg, value: asked.append(value))
    config["worker"]["pipeline"] = "telegram"
    pipelines.execute(config, {"run_id": "fixture", "job_type": "ai_daily", "mode": "pilot",
                               "window_end": "2026-12-09T15:40:00+03:00", "dry_run": dry_run})
    assert asked == [operation]
    assert len(ran) == 1


@pytest.mark.parametrize("dry_run, enabled, status", [
    ("0", True, "confirmed"), ("1", True, "dry_run"),
    ("0", False, None), ("1", False, None),
    ("0", True, "degraded"), ("1", True, "degraded"),
])
def test_ai_daily_passes_canonical_inputs_without_consulting_the_channel_digest(
        config, monkeypatch, capsys, dry_run, enabled, status):
    from benka_integrations import queue

    config["worker"]["pipeline"] = "telegram"
    config["enabled_operations"] += ["worker", "send"]
    catalog = {"ai_daily": {"enabled": enabled, "topic_id": 421}}
    data = {"run_id": "fixture", "job_type": "ai_daily", "mode": "pilot",
            "window_end": "2026-12-09T15:40:00+03:00", "dry_run": dry_run,
            "topic_id": 999}
    calls = []

    async def edition(request, selected_catalog):
        calls.append((request, selected_catalog))
        if status == "degraded":
            return {"status": status, "edition_id": "pilot", "message_ids": [],
                    "reason": "incomplete_telegram_read"}
        return {"status": status, "edition_id": "pilot",
                "message_ids": ["7"] if status == "confirmed" else [], "preview": CHILD_OUTPUT_MARKER}

    modules = {"digest_worker": SimpleNamespace(load_config=lambda: catalog),
               "ai_daily": SimpleNamespace(run_ai_daily=edition)}
    monkeypatch.setattr(pipelines, "importlib", SimpleNamespace(import_module=modules.__getitem__))
    monkeypatch.setattr(pipelines.sys, "argv", ["pipelines", "telegram"])
    monkeypatch.setattr(pipelines.sys, "stdin", io.StringIO(json.dumps(data)))
    monkeypatch.setattr(pipelines.sys, "path", list(pipelines.sys.path))
    monkeypatch.setenv("BENKA_RUN_ID", "untouched-worker-run")
    monkeypatch.setattr(pipelines, "load_manifest", lambda: config)
    monkeypatch.setattr(queue, "connection", lambda cfg: None)

    if not enabled:
        with pytest.raises(PermissionError, match="not enabled"):
            pipelines.main()
        assert not calls
        return
    if status == "degraded" and dry_run == "0":
        with pytest.raises(RuntimeError, match="publication coverage"):
            pipelines.main()
    else:
        pipelines.main()

    assert calls == [({"job_type": "ai_daily", "mode": "pilot",
                       "window_end": data["window_end"], "dry_run": dry_run == "1"}, catalog)]
    record = json.loads(capsys.readouterr().out)
    assert record["edition_id"] == "pilot"
    assert record["status"] == status
    if status == "degraded":
        assert record["reason"] == "incomplete_telegram_read"
        assert record["message_ids"] == []
    elif dry_run == "1":
        assert record["preview"] == CHILD_OUTPUT_MARKER
    else:
        assert "preview" not in record
        assert record["message_ids"] == ["7"]
