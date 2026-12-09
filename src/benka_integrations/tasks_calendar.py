"""Display only confirmed Telegram dates and the three schedules relevant to a tasks brief."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from croniter import croniter

MSK = ZoneInfo("Europe/Moscow")
NAMES = {
    "poll": "benka-tasks-poll",
    "brief": "benka-tasks-brief",
    "last30": "benka-last30days-personal-feed-v1",
}


def record_slots(client, jobs, now):
    from .tasks_brief import PREFIX, dumps

    by_name = {
        item["name"]: item for item in jobs if item.get("name") in NAMES.values()
    }
    data = {}
    for key, name in NAMES.items():
        job = by_name.get(name)
        if job:
            expr = (job.get("schedule") or {}).get("expr")
            if expr and croniter.is_valid(expr):
                data[key] = {"enabled": bool(job.get("enabled")), "expr": expr}
    client.set(
        PREFIX + "calendar",
        dumps({"observed": now.isoformat(), "jobs": data}),
        ex=36 * 3600,
    )


def next_slot(registry, key, now, *, after_issue=False):
    stamp = registry.get("observed")
    if not stamp or now - datetime.fromisoformat(stamp) > timedelta(hours=36):
        return "расписание не подтверждено"
    spec = registry.get("jobs", {}).get(key)
    if not spec:
        return "расписание не найдено"
    if not spec["enabled"]:
        return "расписание на паузе"
    base = datetime.combine(now.date(), time.max, tzinfo=MSK) if after_issue else now
    return croniter(spec["expr"], base).get_next(datetime).strftime("%d.%m в %H:%M")


def moment(value):
    """Date-only evidence must never gain an invented clock time."""
    if not value:
        return ""
    if len(value) == 10:
        return date.fromisoformat(value).strftime("%d.%m.%Y")
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        return timestamp.strftime("%d.%m.%Y")
    return timestamp.astimezone(MSK).strftime("%d.%m в %H:%M")


def record_issue(client, day, receipt):
    from .tasks_brief import PREFIX

    if receipt.get("status") == "confirmed" and receipt.get("sent_at"):
        sent = datetime.fromisoformat(receipt["sent_at"])
        if sent.tzinfo is None:
            return
        client.zadd(PREFIX + "sent-days", {day: sent.timestamp()})
        client.zremrangebyscore(
            PREFIX + "sent-days", "-inf", (sent - timedelta(days=120)).timestamp()
        )


def last_issue(client, now):
    from .tasks_brief import PREFIX

    entries = client.zrevrangebyscore(
        PREFIX + "sent-days", now.timestamp(), "-inf", start=0, num=1, withscores=True
    )
    if not entries:
        return "первая сводка с учётом времени доставки"
    return datetime.fromtimestamp(entries[0][1], MSK).strftime("%d.%m в %H:%M")
