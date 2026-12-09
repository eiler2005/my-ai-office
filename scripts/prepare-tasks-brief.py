#!/usr/bin/env python3
"""Operator-only installation of the two personal jobs into an existing Hermes deployment."""
import argparse
import hashlib
import io
import json
import os
import re
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from benka_integrations.job_registry import build


def put(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        os.fchmod(handle.fileno(), mode)
        if os.getuid() == 0:
            os.fchown(handle.fileno(), 1000, 1000)
    os.replace(handle.name, path)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def button_transport(home, document):
    """The shared ingress owns the bot connection. Only install its namespaced callback."""
    name = "benka-tasks-buttons"
    enabled = document.setdefault("plugins", {}).setdefault("enabled", [])
    if name not in enabled:
        enabled.append(name)
    source = Path(__file__).resolve().parents[1] / "plugins" / name
    return {home / "plugins" / name / file: (source / file).read_bytes()
            for file in ("__init__.py", "plugin.yaml")}


def bound(manifest, receipt):
    raw = manifest.read_bytes()
    data = json.loads(raw)
    proof = json.loads(receipt.read_bytes())
    if (data["mode"] != "production" or proof["command"] != "ACTIVATE_HERMES_BY_DENIS"
            or proof["manifest_sha256"] != hashlib.sha256(raw).hexdigest()
            or not proof["snapshot_sha256"] or proof["old_writers_stopped"] is not True):
        raise ValueError("Existing manifest and activation receipt do not agree")
    return data


def run(state, inputs, apply=False):
    private = state / "private"
    mr, ar = private / "manifests", private / "activation"
    home = state / "runtime/gateway/hermes"
    runtime = home / "benka"
    profile = private / "benka-manifests/personal.json"
    app = json.loads(profile.read_bytes())
    profile_receipt = ar / Path(app["activation_receipt"]).name
    app = bound(profile, profile_receipt)
    schedules = bound(mr/"schedules.json", ar/"schedules.json")
    bound(runtime/"schedules.json", runtime/"activation/schedules.json")
    if json.loads((runtime/"schedules.json").read_bytes()) != schedules:
        raise ValueError("Cron runtime has diverged from the reviewed schedule")
    mapping = json.loads((state/"import/openclaw/telegram-topic-map.json").read_bytes())
    bindings = json.loads((private/"bindings.json").read_bytes())["domains"]["personal"]
    chat = str(mapping["chat_id"])
    item = mapping["topics"]["tasks"]
    thread = str(item["message_thread_id"])
    owners = list(map(str, bindings["users"]))
    if (item["name"].casefold() != "tasks" or not re.fullmatch(r"-[0-9]+", chat)
            or not thread.isdigit() or not owners or any(not o.isdigit() for o in owners)
            or chat not in {str(route["chat_id"]) for route in bindings["routes"]}):
        raise ValueError("Private forum route or owner does not match the reviewed map")
    target = f"telegram:{chat}:{thread}"
    configs = [home/"profiles/personal/config.yaml", home/"config.yaml"]
    changes = {}
    mapped = 0
    for p in configs:
        document = yaml.safe_load(p.read_text())
        if p == home / "config.yaml":
            had_buttons = "benka-tasks-buttons" in document.get("plugins", {}).get("enabled", [])
            changes.update(button_transport(home, document))
            if not had_buttons:
                changes[p] = yaml.safe_dump(document, allow_unicode=True, sort_keys=False).encode()
        plugin = document.get("plugins", {}).get("entries", {}).get("benka", {}).get("settings", {})
        surfaces = plugin.get("surfaces", {})
        k = next((k for k in surfaces if str(k) == thread), None)
        if k is not None:
            if surfaces[k] not in {"conversation", "tasks"}:
                raise ValueError("The chosen topic already belongs to another surface")
            if surfaces[k] != "tasks":
                surfaces[k] = "tasks"
                changes[p] = yaml.safe_dump(document, allow_unicode=True, sort_keys=False).encode()
            mapped += 1
    if not mapped:
        raise ValueError("The private topic has no interactive surface binding")
    source = json.loads((inputs/"sources.json").read_bytes())
    projects = source["projects"]
    if not projects or len(projects)>40 or any(not re.fullmatch("[a-z0-9-]{1,64}",k) for k in projects):
        raise ValueError("Invalid project allowlist")
    if not source["radar_url"].startswith("https://") or len((inputs/"radar-token").read_bytes()) < 32:
        raise ValueError("Invalid poll connection")
    book = json.loads((inputs/"editorial.json").read_text())
    registry = build({"timezone":"Europe/Moscow","tasks_brief":{"enabled":True}})
    jobs, workers = registry["jobs"], registry["workers"]
    if any(n in schedules["jobs"] and schedules["jobs"][n] != j for n,j in jobs.items()):
        raise ValueError("Conflicting existing schedule")
    common = {"projects":projects,"target":target,"owners":owners}
    changes[private/"tasks/brief.json"] = encode(common)
    changes[private/"profile-secrets/personal/tasks.json"] = encode(common)
    changes[private/"tasks/collector.json"] = encode({**common, **source, "radar_token_file":"/run/tasks/radar-token",
        "radar_ca_file":"/run/tasks/radar-ca.crt","last30_dir":"/sources/last30","editorial_file":"/sources/editorial/queue.json"})
    changes[private/"tasks/radar-ca.crt"] = (inputs/"radar-ca.crt").read_bytes()
    changes[private/"tasks/radar-token"] = (inputs/"radar-token").read_bytes()
    editorial = state/"data/tasks/editorial/queue.json"
    if not editorial.exists():
        changes[editorial] = encode(book)
    app["tasks_settings_file"] = "/run/benka/profile-secrets/personal/tasks.json"
    for operation in ("tasks_read", "tasks_editorial"):
        if operation not in app["enabled_operations"]:
            app["enabled_operations"].append(operation)
    app["jobs"]["tasks-poll"] = jobs["tasks-poll"]
    schedules["jobs"].update(jobs)
    manifests = {profile: (app,profile_receipt),
                 mr/"schedules.json": (schedules,ar/"schedules.json"),
                 runtime/"schedules.json": (schedules,runtime/"activation/schedules.json")}
    for name,w in workers.items():
        spec = {"schema":1,"mode":"production","production_connections":True,"domain":"personal",
                "activation_receipt":"/run/benka/activation/"+name+".json","redis_file":"/run/benka/redis-url",
                "private_log_root":"/state/worker-logs","tasks_settings_file":"/run/tasks/config.json",
                "worker":{k:w[k] for k in ("pipeline","stream","group")}}
        if name == "tasks-poll":
            spec.update(enabled_operations=["worker","poll","enqueue"],delivery_targets=[],jobs={"tasks-brief":jobs["tasks-brief"]})
        else:
            spec.update(enabled_operations=["worker","send"],delivery_targets=[target],jobs={})
        manifests[mr/(name+".json")] = (spec,ar/(name+".json"))
    for p,(m,_) in manifests.items():
        changes[p] = encode(m)
    result = {"verified_topic":"tasks","owner_count":len(owners),"projects":len(projects),
              "schedules": {n:s["schedule"] for n,s in jobs.items()}}
    if not apply:
        return result
    os.umask(0o077)
    backups=private/"backups";backups.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup=backups/("before-tasks-"+stamp+".tgz")
    snapshot_paths=set(changes) | {v[1] for v in manifests.values()} | {home/"cron/jobs.json",private/"compose.env"}
    snapshot={p:p.read_bytes() if p.is_file() else None for p in snapshot_paths}
    with tarfile.open(backup,"x:gz") as archive:
        for p,raw in snapshot.items():
            if raw is not None:
                info=tarfile.TarInfo(str(p.relative_to(state)));info.size=len(raw);info.mode=0o600
                archive.addfile(info,io.BytesIO(raw))
    if any((p.read_bytes() if p.is_file() else None)!=old for p,old in snapshot.items()):
        raise RuntimeError("Deployment state changed during snapshot; retry before applying")
    sha=hashlib.sha256(backup.read_bytes()).hexdigest()
    for path,(_,receipt) in manifests.items():
        changes[receipt]=encode({"command":"ACTIVATE_HERMES_BY_DENIS",
            "manifest_sha256":hashlib.sha256(changes[path]).hexdigest(),"snapshot_sha256":sha,"old_writers_stopped":True})
    for directory in (private/"tasks",state/"data/tasks",editorial.parent,home/"plugins",home/"plugins/benka-tasks-buttons",
                      state/"data/worker/tasks-poll",state/"data/worker/tasks-brief"):
        directory.mkdir(exist_ok=True,parents=True)
        if os.getuid()==0: os.chown(directory,1000,1000)
    written = []
    try:
        for p,raw in changes.items():
            if snapshot.get(p) == raw: continue
            put(p,raw)
            written.append(p)
    except BaseException:
        for p in reversed(written):
            if snapshot[p] is None: p.unlink(missing_ok=True)
            else: put(p,snapshot[p])
        raise
    return {**result,"snapshot":backup.name,"sha256":sha}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state",type=Path)
    parser.add_argument("inputs",type=Path)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.state,args.inputs,args.apply)))
