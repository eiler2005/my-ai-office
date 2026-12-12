"""The versioned Telegram layout and rich-text transport for the personal tasks topic."""

from __future__ import annotations

import asyncio
import html
import re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from . import tasks_calendar as calendar, tasks_sources as sources

FORMAT = "tasks-html-v5"
CUSTOM = '<tg-emoji emoji-id="5368324170671202286">👍</tg-emoji>'
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()


def day_label(value):
    day = date.fromisoformat(str(value)[:10])
    return f"{day.day} {MONTHS[day.month - 1]}"


def esc(value, limit=180):
    text = " ".join(str(value or "").split())
    encoded = text.encode("utf-16-le")
    if len(encoded) > limit * 2:
        prefix = encoded[: (limit - 1) * 2].decode("utf-16-le", errors="ignore")
        text = prefix.rsplit(" ", 1)[0].rstrip(",.:") + "…"
    return html.escape(text)


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def units(markup):
    parser = Plain()
    parser.feed(markup)
    return len("".join(parser.parts).encode("utf-16-le")) // 2


def source_link(item):
    url = sources.url_key(item.get("url"))
    if not url:
        return ""
    host = urlsplit(url).hostname or ""
    names = {
        "digitaleconomy.stanford.edu": "Stanford Digital Economy Lab",
        "simonwillison.net": "Simon Willison",
        "newsletter.pragmaticengineer.com": "The Pragmatic Engineer",
    }
    label = item.get("source") if item.get("discussion") else None
    label = label or names.get(host, host.removeprefix("www."))
    return f'<a href="{html.escape(url, quote=True)}">{esc(label, 60)}</a>'


def inventory(client, cfg, now):
    from .tasks_brief import local, read

    rows = []
    for key, name in cfg["projects"].items():
        cached = read(client, "project:" + key)
        data = cached.get("data", {})
        bank = next((a for a in data.get("authorities", []) if a["key"] == "bank"), {})
        observed = bank.get("last_success_at")
        fresh = bool(
            observed
            and not cached.get("error")
            and local(observed).date() == now.date()
        )
        rows.append((key, name, data, local(observed) if observed else None, fresh))
    return rows


def project_line(row, previous=None, *, today):
    _, name, project, observed, fresh = row
    if not observed:
        return f"<b>{esc(name, 60)}</b> — пока нет подтверждённого статуса."
    status = project.get("status", {})
    label = status.get("label") or "статус пока не указан"
    stamp = "" if fresh else f" · данные на {observed:%d.%m %H:%M}"
    if status.get("source") == "review" and status.get("recorded_at"):
        stamp += " · оценка от " + calendar.moment(status["recorded_at"])
    if status.get("stale"):
        label += " (оценка требует обновления)"
    lines = [f"<b>{esc(name, 60)}</b> — {esc(label, 95)}{stamp}"]
    commitments = project.get("commitments", [])
    completed = sorted((v for v in commitments if v["state"] == "done"),
                       key=lambda v: v.get("accepted_at") or "", reverse=True)
    last = completed[0] if completed else {}
    if last:
        when = calendar.moment(last.get("accepted_at"))
        caption = esc(last.get("result_label") or last["label"], 180)
        lines.append(f"Принято {when} · {caption}" if when else f"Последний результат · {caption}")
    if fresh:
        changes = project_changes(project, previous, shown_result=last.get("id"))
        if changes:
            lines.append("Изменилось · " + "\n".join(changes[:3]))
    opened = sorted((v for v in commitments if v["state"] == "open"),
                    key=lambda v: v.get("due_on") or "9999")
    for task in opened[:2]:
        due = f" · срок {day_label(task['due_on'])}" if task.get("due_on") else ""
        if fresh and task.get("due_on") and task["due_on"] < today:
            due += " (срок прошёл)"
        lines.append(f"{'В работе' if fresh else 'На тот момент в работе'} · {esc(task['label'], 105)}{due}")
    if fresh:
        note = last.get("attention")
        action = project.get("next_action", {}).get("label")
        if note:
            lines.append("Требует внимания · " + esc(note, 160))
        if action and action != note and all(action != v["label"] for v in opened[:2]):
            lines.append("Дальше · " + esc(action, 160))
    return "\n".join(lines)


def project_changes(project, previous, *, shown_result):
    changes = []
    if previous:
        before = previous.get("status", {}).get("label")
        after = project.get("status", {}).get("label")
        if before and after and before != after:
            changes.append(f"{esc(before, 55)} → {esc(after, 55)}")
        old = {v["id"]: v for v in previous.get("commitments", []) if v.get("id")}
        for task in project.get("commitments", []):
            if not task.get("id"):
                continue
            prior = old.get(task["id"])
            title = esc(task["label"], 100)
            if task["state"] == "done" and task["id"] != shown_result and (not prior or prior["state"] != "done"):
                changes.append(f"завершено дело «{title}»")
            if task["state"] == "open":
                if not prior:
                    changes.append(f"появилось дело «{title}»")
                elif prior["state"] != "open":
                    changes.append(f"снова в работе «{title}»")
                elif prior.get("due_on") != task.get("due_on"):
                    due = day_label(task["due_on"]) if task.get("due_on") else "пока не назначен"
                    if prior.get("due_on") and task.get("due_on"):
                        changes.append(f"срок по делу «{title}» перенесли с {day_label(prior['due_on'])} на {due}")
                    else:
                        changes.append(f"новый срок по делу «{title}» — {due}")
        def revision(p):
            return next((a.get("revision") for a in p.get("authorities", [])
                         if a["key"] == "checkout" and a.get("result") == "ok"), None)
        if revision(previous) and revision(project) and revision(previous) != revision(project):
            changes.append("обновилась версия кода")
        elif "checkout" in project.get("changes", []):
            changes.append("с предыдущего опроса обновилась версия кода")
    elif "checkout" in project.get("changes", []):
        changes.append("с предыдущего опроса обновилась версия кода")
    return changes


def compose(client, cfg, now, *, pitches=None, rows=None, cards=None):
    from .tasks_brief import PREFIX, read, stories
    from .tasks_editorial import research_cards

    if rows is None:
        rows = inventory(client, cfg, now)
    if pitches is None:
        _, pitches = stories(client, now, "daily")
    if cards is None:
        cards = research_cards(client, now, pitches)
    prior = client.zrevrangebyscore(PREFIX + "sent-days",
                                    "(" + str(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()),
                                    "-inf", start=0, num=1)
    previous = read(client, "brief:" + prior[0]).get("projects", {}) if prior else {}
    today = now.date().isoformat()
    title = f"<b>Радар проектов · {day_label(today)}</b>"
    if rows and not any(row[-1] for row in rows):
        title += "\nСегодня свежих статусов нет. Ниже — последние известные данные."
    details = [project_line(row, previous.get(row[0]), today=today) for row in rows]
    plans = read(client, "editorial").get("data", {}).get("plans", [])
    tail = ["<b>Сегодня</b> · " + esc(p["label"], 120) for p in plans[:3] if p.get("date") == today]
    findings = []
    for key, item in [(f"pitch{i}", p) for i, p in enumerate(pitches[:2], 1)] + [
        (k, cards[k]) for k in ("reddit1", "last301") if k in cards
    ]:
        label = esc(item["title"], 135)
        note = item.get("why")
        body = f"<b>{label}</b>"
        if note and note.casefold() != item["title"].casefold():
            body += "\n" + esc(note, 280)
        link = source_link(item)
        stamp = calendar.moment(item.get("date") or item.get("edition"))
        if link:
            when = (" · " if item.get("date") else " · выпуск ") + stamp if stamp else ""
            body += "\n" + link + when
        if key.startswith("pitch") and item.get("action"):
            body += "\nДля нас · " + esc(item["action"], 160)
        findings.append(body)
    if findings:
        tail.append("<b>Что интересного</b>\n" + "\n\n".join(findings))
    else:
        failed = [label for key, label in (("last30", "Last30Days"), ("reddit", "Reddit Radar"))
                  if read(client, key).get("error")]
        summary = "Новых материалов для этой сводки пока нет."
        if failed:
            summary += " Не удалось проверить " + " и ".join(failed) + "."
        tail.append("<b>Что интересного</b>\n" + summary)
    sections = [title, *details, *tail]
    while units("\n\n".join(sections)) > 4000 and details:
        # Keep at least the name, status and observation date of every pilot project.
        fullest = max(range(len(details)), key=lambda i: units(details[i]) if "\n" in details[i] else 0)
        if "\n" in details[fullest]:
            details[fullest] = details[fullest].rsplit("\n", 1)[0]
        else:
            details.pop()
        sections = [title, *details, *tail]
    return "\n\n".join(sections), pitches


def transmit(target, markup, *, edit=None, reply=None, buttons=None, format_id=FORMAT):
    from dotenv import dotenv_values
    from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, ReplyParameters
    from telegram.error import BadRequest
    from hermes_constants import get_hermes_home

    platform, chat, thread = target.split(":")
    if (
        platform != "telegram"
        or not re.fullmatch(r"-[0-9]+", chat)
        or not thread.isdigit()
    ):
        raise ValueError("Expected the configured Telegram forum route")
    token = dotenv_values(Path(get_hermes_home()) / ".env").get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise PermissionError("Telegram credential is unavailable in the sender")

    async def perform():
        async with Bot(token) as bot:
            kwargs = {
                "chat_id": int(chat),
                "text": markup,
                "parse_mode": "HTML",
                "link_preview_options": LinkPreviewOptions(is_disabled=True),
            }
            if edit:
                method = bot.edit_message_text
                kwargs["message_id"] = int(edit)
            else:
                method = bot.send_message
                kwargs["message_thread_id"] = int(thread)
                if reply:
                    kwargs["reply_parameters"] = ReplyParameters(message_id=int(reply))
            if buttons:
                kwargs["reply_markup"] = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=data)
                                                               for label, data in row] for row in buttons])
            try:
                result = await method(**kwargs)
            except BadRequest as exc:
                if CUSTOM not in markup or "emoji" not in str(exc).casefold():
                    raise
                # Telegram has explicitly rejected the request. Fall back to the Unicode glyph.
                kwargs["text"] = markup.replace(CUSTOM, "👍")
                result = await method(**kwargs)
            if (
                str(result.chat.id) != chat
                or str(result.message_thread_id) != thread
                or (edit and str(result.message_id) != str(edit))
            ):
                raise ValueError("Telegram returned a different destination")
            types = sorted(
                {str(getattr(e.type, "value", e.type)) for e in result.entities}
            )
            return {
                "message_id": str(result.message_id),
                "format": format_id,
                "sent_at": result.date.isoformat(),
                "buttons": [b.callback_data for row in result.reply_markup.inline_keyboard for b in row]
                if result.reply_markup else [],
                "edited_at": result.edit_date.isoformat() if result.edit_date else None,
                "entities": types,
                "previews_disabled": bool(
                    result.link_preview_options
                    and result.link_preview_options.is_disabled
                ),
            }

    return asyncio.run(perform())
