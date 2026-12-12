"""Personal project checks and one receipt-backed daily brief."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import tasks_sources as sources, tasks_telegram, tasks_calendar
from .config import require_active
from .delivery import _journal_key, send
from .queue import enqueue

MSK = ZoneInfo("Europe/Moscow")
PREFIX = "benka:tasks:v1:"
DISCUSSION_FEEDS = ("reddit_pulse", "reddit_selection", "reddit_snapshot")
FEEDS = ("editorial", "last30", "reddit", *DISCUSSION_FEEDS)
VIEWS = {"status", "overdue", "ideas", "last30", "reddit", "outline"}


def clock():
    return datetime.now(MSK)


def dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def settings(config):
    if config.get("domain") != "personal":
        raise PermissionError("The tasks brief belongs to the personal profile")
    return json.loads(Path(config["tasks_settings_file"]).read_text())


def read(client, key):
    raw = client.get(PREFIX + key)
    return json.loads(raw) if raw else {}


def record(client, key, get, now):
    old = read(client, key)
    try:
        value = get()
    except Exception as exc:
        # Keep a usable last observation and never return transport errors to chat.
        row = {**old, "attempt": now.isoformat(), "error": type(exc).__name__}
    else:
        row = {"data": value, "attempt": now.isoformat(), "success": now.isoformat(), "error": ""}
    client.set(PREFIX + key, dumps(row))
    return row


def selected(cfg, key):
    if key and key not in cfg["projects"]:
        raise ValueError("Unknown project key")
    return [key] if key else list(cfg["projects"])


def collect(client, cfg, key, now):
    keys = selected(cfg, key)
    # A transport failure applies to this request only. Other project keys keep their own cache.
    try:
        response = {row["key"]: row for row in sources.radar(cfg, keys)}
    except Exception:
        response = {}

    for name in keys:
        def project(name=name):
            row = response[name]
            bank = next(a for a in row["authorities"] if a["key"] == "bank")
            if bank["result"] != "ok":
                raise ValueError("Bank unavailable")
            return row
        record(client, "project:" + name, project, now)
    if not key:
        record(client, "editorial", lambda: sources.editorial(cfg, now.date().isoformat()), now)
        record(client, "last30", lambda: sources.last30(cfg), now)
        record(client, "reddit", lambda: sources.reddit(cfg), now)
        if cfg.get("reddit_url"):
            record(client, "reddit_pulse", lambda: sources.reddit_pulse(cfg), now)
            record(client, "reddit_selection", lambda: sources.reddit_selection(cfg), now)
            record(client, "reddit_health", lambda: sources.reddit_health(cfg), now)
        if cfg.get("editorial_file"):
            snapshots = Path(cfg["editorial_file"]).parent / "reddit-snapshots"
            if snapshots.is_dir() or read(client, "reddit_snapshot"):
                record(client, "reddit_snapshot",
                       lambda: sources.reddit_snapshot(snapshots, now.date().isoformat()), now)


def local(value):
    return datetime.fromisoformat(value).astimezone(MSK)


def project_text(client, cfg, key, now, details=False, overdue_only=False):
    keys = selected(cfg, key)
    today = now.date().isoformat()
    good, done, times, late, upcoming, unknown, notes = [], 0, [], [], [], [], []
    for k in keys:
        snapshot = read(client, "project:" + k)
        p = snapshot.get("data", {})
        label = cfg["projects"][k]
        bank = next((a for a in p.get("authorities", []) if a["key"] == "bank"), {})
        observed = bank.get("last_success_at")
        if snapshot.get("error") or not observed or local(observed).date() != now.date():
            suffix = local(observed).strftime("%d.%m %H:%M") if observed else "ещё нет сверки"
            unknown.append(f"{label} ({suffix})")
            continue
        good.append(k)
        times.append(local(observed))
        tasks = p.get("commitments", [])
        accepted = sum(v["state"] == "done" for v in tasks)
        done += accepted
        local_open = [v for v in tasks if v["state"] == "open"]
        if details and not overdue_only:
            status = p.get("status", {})
            origin = {"owner": "владелец", "review": "обзор", "none": "нет оценки"}.get(status.get("source"), "обзор")
            if status.get("stale"):
                origin += ", нужна сверка"
            notes.append(f"{label} · {status.get('label', 'нет статуса')} ({origin}). Принято {accepted}, открыто {len(local_open)}.")
            action = p.get("next_action", {}).get("label")
            if action:
                notes.append("  → " + sources.line(action, 170))
        for v in local_open:
            due = v.get("due_on")
            if due:
                detail = f"{label} · {v['label']}"
                if details:
                    detail += f" · {v['period']}"
                (late if due < today else upcoming).append((due, detail))
        if details and any(a["result"] != "ok" for a in p["authorities"] if a["key"] == "checkout"):
            notes.append(label + " · рабочая папка недоступна, банк проверен.")
        if details and p.get("changes"):
            kinds = {"bank": "обязательства", "checkout": "версия кода"}
            notes.append("  Изменилось: " + ", ".join(kinds.get(v, v) for v in p["changes"]))
    lines = [f"Проекты · проверено {len(good)}/{len(keys)}" +
             (f" к {max(times):%H:%M} МСК." if times else ".")]
    if good:
        lines.append(f"Принято {done}. Просрочено {len(late)} по проверенным проектам.")
    def due_line(item):
        day, name = item
        return f"{datetime.fromisoformat(day):%d.%m} — {name}"
    lines.extend("⚠ " + due_line(v) for v in sorted(late)[:5])
    if len(late) > 5:
        lines.append(f"Ещё {len(late) - 5} — запроси конкретный проект.")
    if upcoming and not overdue_only:
        lines.append("Ближайший срок " + due_line(min(upcoming)))
    if unknown:
        lines.append("Свежих данных нет: " + ", ".join(unknown))
    return "\n".join(lines + notes)


def stories(client, now, view, *, history=True):
    state = {k: read(client, k) for k in FEEDS}
    today = now.date().isoformat()
    recent = (now.date() - timedelta(days=7)).isoformat()
    pool = {}
    headings = {}
    for k, s in state.items():
        d = s.get("data", {})
        edition = (d.get("edition") or "")[:10]
        headings[k] = (edition or "дата неизвестна") + (" · сверка недоступна" if s.get("error") else "")
        if k == "last30" and d.get("coverage"):
            headings[k] += " · запросы " + d["coverage"]
        pool[k] = d.get("items", [])
        # A cached digest may be read explicitly. Old research never becomes a new daily pitch.
        if view == "daily" and (s.get("error") or not edition or
                               (k == "last30" and edition != today) or
                               (k == "reddit" and edition < (now.date() - timedelta(days=14)).isoformat()) or
                               (k == "editorial" and s.get("success","")[:10] != today)):
            pool[k] = []
    if view == "reddit":
        health = read(client, "reddit_health")
        observed = health.get("data", {})
        status = {"ok": "получено", "empty": "пусто", "failed": "ошибка"}.get(
            observed.get("status"), "покрытие неизвестно")
        count = observed.get("count")
        note = f"Сбор Reddit за {observed['edition']} · {status}" if observed.get("edition") else ""
        if note and count is not None:
            note += f" · {count} записей"
        if health.get("error"):
            note = (note + " · " if note else "") + "свежая сверка сбора недоступна"
        names = zip(("Reddit Pulse", "Выборка Compass", "Снимок Compass"), DISCUSSION_FEEDS)
        coverage = [f"{name} · {headings[key]}" for name, key in names if state[key]]
        if note:
            coverage.append(note)
        threads = [item for key in DISCUSSION_FEEDS for item in pool[key] if item["date"] <= today]
        threads = sorted(threads, key=lambda item: (item["date"] >= recent, bool(item.get("action"))), reverse=True)
        if threads and all(item["date"] < recent for item in threads):
            coverage.append("Архивные обсуждения · за последние 7 дней находок нет")
        return "\n".join(coverage) or "Reddit Radar · " + headings["reddit"], sources.distinct(
            threads + pool["reddit"], count=3)
    if view == "last30":
        return "Last30Days · " + headings[view], sources.distinct(pool[view], count=3)
    blocked = set(state["editorial"].get("data", {}).get("excluded", []))
    if history:
        blocked.update(client.zrangebyscore(PREFIX + "used", (now - timedelta(days=14)).timestamp(), "+inf"))
    owned = sources.distinct(pool["editorial"], blocked, count=1)
    # Prefer a distinct curated story for the second slot.
    feed_order = ("reddit", "last30") if now.date().toordinal() % 2 else ("last30", "reddit")
    policy = dict(state["editorial"].get("data", {}), earliest=(now.date() - timedelta(days=14)).isoformat())
    curated = [v for k in feed_order for v in pool[k] if sources.pitchable(v, policy, today)]
    discussion_policy = {**policy, "earliest": recent, "research_domains": ["reddit.com"]}
    discussions = [
        item for key in DISCUSSION_FEEDS for item in pool[key]
        if not state[key].get("error") and state[key].get("success", "")[:10] == today
        and recent <= item["date"] <= today and item.get("action")
        and sources.pitchable(item, discussion_policy, today)
    ]
    if view == "daily" and discussions:
        week_start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
        days = client.zrangebyscore(PREFIX + "sent-days", week_start.timestamp(),
                                   "(" + str(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()))
        shown = sum(
            row.get("discussion", False)
            for day in days
            for row in read(client, "list:" + day).get("pitches", [])
        )
        discussions = sources.distinct(discussions, blocked | {item["url"] for item in owned},
                                       count=2 - shown) if shown < 2 else []
    return "Темы для канала", sources.distinct(owned + discussions + curated, blocked, count=2)


def story_lines(items, *, expanded=False):
    lines = []
    for n, s in enumerate(items, 1):
        lines.append(f"{n}. {s['title']} · {s['source']}" + (f" · {s['date']}" if s.get("date") else ""))
        note = s.get("action") or s.get("why")
        if note:
            lines.append(sources.line(note, 190 if expanded else 110))
        lines.append(s["url"])
    return lines


def render(client, cfg, now, *, view="daily", key="", pick=1, original=""):
    if view == "daily":
        return tasks_telegram.compose(client, cfg, now)
    if view in {"status", "overdue"}:
        return project_text(client, cfg, key, now, details=True, overdue_only=view == "overdue"), []
    if view == "outline":
        if original and not re.fullmatch(r"(?:m[0-9]{1,24}|[0-9]{4}-[0-9]{2}-[0-9]{2})", original):
            raise ValueError("Invalid pitch reference")
        prior = (read(client, "list:" + original) if original else read(client, "latest-list"))
        items = prior.get("pitches", [])
        if pick < 1 or pick > len(items):
            return "Для этого сообщения нет выбранной темы. Запроси «дай темы» или ответь на утреннюю сводку.", []
        s = items[pick-1]
        return "\n".join([s["title"], s["url"], "План черновика для Telegram",
                          "1. Начни с одного случая, в котором читатель узнает свою задачу.",
                          "2. Покажи, что именно подтверждает источник.",
                          "3. Разбери собственный пример и действие для читателя.",
                          s.get("action") or s.get("why") or "Собери один конкретный пример."]), []
    heading, items = stories(client, now, view, history=False)
    return "\n".join([heading] + (story_lines(items, expanded=True) or ["Подтверждённых находок пока нет."])), items


def deliver(client, config, cfg, data, now):
    from . import tasks_editorial as desk
    manual = data.get("manual") == "1"
    if not manual and data.get("scheduled_for") and local(data["scheduled_for"]).date() != now.date():
        return {"ok": True, "skipped": "past_slot"}
    day = now.date().isoformat()
    identity = "manual:" + data["run_id"] if manual else "brief:" + day
    frozen_key = PREFIX + identity
    previous = client.get(frozen_key)
    if previous:
        artifact = json.loads(previous)
    else:
        if manual:
            text, pitches = render(client, cfg, now, view="status", key=data.get("project", ""))
            text = "<b>Свежая сверка Radar</b>\n\n" + tasks_telegram.html.escape(text[:3500])
        else:
            _, pitches = stories(client, now, "daily")
            rows = tasks_telegram.inventory(client, cfg, now)
            cards = desk.save_edition(client, cfg, now, pitches, rows=rows)
            text, pitches = tasks_telegram.compose(client, cfg, now, pitches=pitches, rows=rows, cards=cards)
        artifact = {"text": text, "pitches": pitches, "target": cfg["target"], "format": tasks_telegram.FORMAT}
        if not manual:
            artifact["buttons"] = desk.buttons(cards, day)
            artifact["projects"] = {key: project for key, _, project, observed, _ in rows if observed}
        client.set(frozen_key, dumps(artifact), nx=True, ex=90*86400)
        artifact = json.loads(client.get(frozen_key))
    rich = artifact.get("format") in {"tasks-html-v2", "tasks-html-v3", "tasks-html-v4", tasks_telegram.FORMAT}
    transport = tasks_telegram.transmit if rich else None
    if artifact.get("buttons"):
        transport = lambda t, x: tasks_telegram.transmit(t, x, buttons=artifact["buttons"])
    receipt = send(client, config, delivery_id=PREFIX + identity, target=artifact["target"], text=artifact["text"],
                   transport=transport, format_id=artifact.get("format",""))
    if receipt["status"] == "confirmed":
        if not manual:
            tasks_calendar.record_issue(client, day, receipt)
            desk.bind_message(client,day,receipt)
        with client.pipeline(transaction=True) as pipe:
            pipe.set(PREFIX + "message:" + receipt["message_id"], dumps({"pitches": artifact["pitches"]}), ex=30*86400)
            if not manual:
                cards = read(client, "desk:edition:" + day)
                urls = {cards[k]["url"]: now.timestamp() for k in ("reddit1", "last301")
                        if k in cards and cards[k].get("url")}
                if urls:
                    pipe.zadd(PREFIX + "used", urls, nx=True)
                pipe.zremrangebyscore(PREFIX + "used", "-inf", (now - timedelta(days=14)).timestamp())
            if not manual and artifact["pitches"]:
                listing = dumps({"pitches": artifact["pitches"]})
                pipe.set(PREFIX + "list:" + day, listing, ex=30*86400)
                pipe.set(PREFIX + "latest-list", listing, ex=30*86400)
                pipe.zadd(PREFIX + "used", {p["url"]: now.timestamp() for p in artifact["pitches"]}, nx=True)
            pipe.execute()
    return receipt


def revise_today(client, config, now):
    """Edit a confirmed brief in its original topic, keeping its delivery and pitch identities."""
    from . import tasks_editorial as desk
    cfg = settings(config)
    day = now.date().isoformat()
    original_id = PREFIX + "brief:" + day
    raw = client.get(_journal_key(original_id))
    frozen = read(client, "brief:" + day)
    receipt = json.loads(raw) if raw else {}
    if (receipt.get("status") != "confirmed" or receipt.get("target") != cfg["target"]
            or frozen.get("target") != cfg["target"] or not str(receipt.get("message_id","")).isdigit()):
        raise ValueError("No confirmed daily brief for the configured topic")
    if frozen.get("format") == tasks_telegram.FORMAT:
        return receipt
    message = receipt["message_id"]
    edit_key = PREFIX + "edit:" + tasks_telegram.FORMAT + ":" + day + ":" + message
    markup = client.get(edit_key)
    current = {i["url"]: i for i in read(client, "editorial").get("data", {}).get("items", [])}
    pitches = [current.get(i["url"], i) for i in frozen["pitches"]]
    cards = desk.save_edition(client,cfg,now,pitches)
    keyboard = desk.buttons(cards,day)
    if not markup:
        content, _ = tasks_telegram.compose(client, cfg, now, pitches=pitches, cards=cards)
        client.set(edit_key, content, nx=True, ex=90*86400)
        markup = client.get(edit_key)
    edited = send(client, config, delivery_id=edit_key, target=cfg["target"], text=markup,
                  transport=lambda target, text: tasks_telegram.transmit(target, text, edit=message, buttons=keyboard),
                  format_id=tasks_telegram.FORMAT)
    tasks_calendar.record_issue(client, day, edited)
    desk.bind_message(client,day,edited)
    return edited


def run(config, client, data):
    cfg, now = settings(config), clock()
    service = config["worker"]["pipeline"]
    if service == "tasks-poll":
        require_active(config, "poll")
        key = data.get("project", "")
        collect(client, cfg, key, now)
        if data.get("manual") == "1":
            enqueue(client, config, "tasks-brief", "manual:" + data["run_id"], {"manual": "1", "project": key})
        return {"ok": True}
    if service == "tasks-brief":
        return deliver(client, config, cfg, data, now)
    raise ValueError("Unassigned tasks worker")


def authorize_topic(config, session):
    require_active(config, "tasks_read")
    cfg = settings(config)
    expected = cfg["target"].split(":")
    if (expected != [session("PLATFORM"), session("CHAT_ID"), session("THREAD_ID")]
            or session("USER_ID") not in cfg["owners"] or not session("MESSAGE_ID")):
        raise PermissionError("Use the configured personal tasks topic")
    return cfg


def from_chat(config, args, session):
    cfg = authorize_topic(config, session)
    from .queue import connection
    client = connection(config)
    view = args["job"].removeprefix("tasks-")
    key = args.get("project", "")
    selected(cfg, key)
    if view == "refresh":
        incoming = session("MESSAGE_ID")
        slot = "manual:" + hashlib.sha256((cfg["target"] + incoming + "|" + key).encode()).hexdigest()
        enqueue(client, config, "tasks-poll", slot, {"project": key, "manual": "1"})
        return {"queued": True, "reply": "Результат свежей сверки придёт в эту тему."}
    if view not in VIEWS:
        raise ValueError("Unknown tasks view")
    now = clock()
    if key and view == "status":
        from .tasks_chat import project_answer
        message, pitches = project_answer(client, cfg, key, now), []
    else:
        message, pitches = render(client, cfg, now, view=view, key=key, pick=int(args.get("pick",1)),
                                  original=args.get("reference", ""))
    if pitches:
        ref = "m" + session("MESSAGE_ID")
        listing = dumps({"pitches": pitches})
        with client.pipeline(transaction=True) as pipe:
            pipe.set(PREFIX + "list:" + ref, listing, ex=30*86400)
            pipe.set(PREFIX + "latest-list", listing, ex=30*86400)
            pipe.execute()
        return {"text": message, "reference": ref}
    return {"text": message, "project_keys": cfg["projects"]}
