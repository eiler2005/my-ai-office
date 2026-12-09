"""Rehearse a cold session/cron upgrade using two installed Hermes interpreters.

Run: python3 tests/upgrades/hermes_state_roundtrip.py BASELINE_PYTHON CANDIDATE_PYTHON
Both interpreters receive only disposable homes containing synthetic data.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def fixture_phase(phase):
    from cron import jobs
    from hermes_state import SessionDB
    from hermes_cli.version_info import get_version_info

    home = Path(os.environ["HERMES_HOME"])
    if phase == "seed":
        (home / "config.yaml").write_text("timezone: Europe/Moscow\ndatabase:\n  journal_mode: delete\n")
        for name, paused in (("morning", False), ("reserve", True)):
            jobs.create_job(prompt="", schedule="0 8 * * *", name=name, no_agent=True,
                            script="fixture.py", deliver="local", failure_deliver="local", paused=paused)
    for domain in ("personal", "work"):
        directory = home / "profiles" / domain
        directory.mkdir(parents=True, exist_ok=True)
        with closing(SessionDB(db_path=directory / "state.db")) as db:
            session = "fixture-" + domain
            turns = [("user", domain + " question"), ("assistant", domain + " answer")]
            if phase == "seed":
                db.create_session(session, source="telegram")
                for role, content in turns:
                    db.append_message(session, role, content)
            if phase == "reopen":
                turns.append(("user", domain + " next"))
            assert db.get_session(session)["source"] == "telegram"
            assert [(m["role"], m["content"]) for m in db.get_messages_as_conversation(session)] == turns
            if phase == "upgrade":
                db.append_message(session, "user", domain + " next")
    keys = ("id", "name", "enabled", "schedule", "script", "no_agent", "deliver", "failure_deliver", "next_run_at")
    records = sorted(jobs.list_jobs(include_disabled=True), key=lambda job: job["name"])
    assert [(job["name"], job["enabled"]) for job in records] == [("morning", True), ("reserve", False)]
    runtime = get_version_info()
    print(json.dumps({"version": runtime.display_version, "commit": runtime.commit,
                      "jobs": [{key: job.get(key) for key in keys} for job in records]}))


def run(python, home, phase):
    env = {"HOME": str(home.parent), "PATH": os.defpath, "HERMES_HOME": str(home),
           "HERMES_DISABLE_UPDATE_CHECK": "1", "HERMES_DISABLE_LAZY_INSTALLS": "1"}
    result = subprocess.run([python, "-I", str(Path(__file__).resolve()), "--phase", phase],
                            cwd=home, env=env, text=True, stdout=subprocess.PIPE,
                            check=True, timeout=60)
    return json.loads(result.stdout)


def compare(baseline, candidate):
    with tempfile.TemporaryDirectory(prefix="benka-upgrade-state-") as temp:
        root = Path(temp)
        original, snapshot, trial, rollback = (root / n for n in ("original", "snapshot", "trial", "rollback"))
        original.mkdir()
        old = run(baseline, original, "seed")
        shutil.copytree(original, snapshot)
        shutil.copytree(snapshot, trial)
        new = run(candidate, trial, "upgrade")
        assert old["commit"] and new["commit"] and old["commit"] != new["commit"], "Expected distinct runtime commits"
        assert new["jobs"] == old["jobs"], "Cron definitions changed on first open"
        assert run(candidate, trial, "reopen") == new, "Reopen changed the cron store or runtime identity"
        shutil.copytree(snapshot, rollback)
        assert run(baseline, rollback, "restore") == old, "Baseline restore differs from the original"
        print(f"PASS {old['version']} ({old['commit'][:12]}) -> {new['version']} ({new['commit'][:12]}): "
              "both profile transcripts, candidate append/reopen, cron identities and cold restore")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--phase"]:
        fixture_phase(sys.argv[2])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("baseline_python", type=Path)
        parser.add_argument("candidate_python", type=Path)
        args = parser.parse_args()
        # Preserve venv entry-point symlinks. Resolving them would select the base interpreter.
        compare(args.baseline_python.absolute(), args.candidate_python.absolute())
