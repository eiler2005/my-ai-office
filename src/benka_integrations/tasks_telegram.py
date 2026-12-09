"""The versioned Telegram layout and rich-text transport for the personal tasks topic."""

from __future__ import annotations

import asyncio
import html
import re
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from . import tasks_calendar as calendar, tasks_sources as sources

FORMAT = "tasks-html-v4"
CUSTOM = '<tg-emoji emoji-id="5368324170671202286">👍</tg-emoji>'
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
WEEKDAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()


def day_label(value):
    day = date.fromisoformat(str(value)[:10])
    return f"{day.day} {MONTHS[day.month - 1]}"


def esc(value, limit=180):
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",.:") + "…"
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
    label = names.get(host, host.removeprefix("www."))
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


def project_line(row):
    _, name, p, observed, fresh = row
    if not fresh:
        return f"<b>{esc(name, 60)}</b> · " + (
            f"последняя сверка {observed:%d.%m %H:%M} МСК."
            if observed
            else "ожидает первой сверки."
        )
    tasks = p.get("commitments", [])
    completed = [v for v in tasks if v["state"] == "done"]
    opened = [v for v in tasks if v["state"] == "open"]
    # Prefer the two most recent accepted periods. Their labels have been approved for this topic.
    completed.sort(key=lambda v: v.get("accepted_at") or "", reverse=True)
    result = f"<b>{esc(name, 60)}</b> · банк {observed:%d.%m в %H:%M}"
    for v in completed[:2]:
        stamp = calendar.moment(v.get("accepted_at"))
        caption = esc(v.get("result_label") or v["label"], 135)
        result += f"\nПринято {stamp or 'без отметки времени'} · {caption}"
    if not completed:
        result += "\nПринятых результатов пока нет."
    if opened:
        dated = sorted(
            (v for v in opened if v.get("due_on")), key=lambda v: v["due_on"]
        )
        if dated:
            v = dated[0]
            result += (
                f"\nСледующий срок · {day_label(v['due_on'])} — {esc(v['label'], 85)}."
            )
        else:
            result += f"\n→ Открыто {len(opened)}, срок ещё не согласован."
    else:
        cycle = p.get("report_cycle") or "Дата следующего выпуска ещё не назначена."
        result += "\n" + esc(cycle, 115)
    note = next((v["attention"] for v in completed[:2] if v.get("attention")), "")
    action = p.get("next_action", {}).get("label")
    if note or action:
        result += "\n<i>Обратить внимание</i> · " + esc(note or action, 160)
    return result


def compose(client, cfg, now, *, pitches=None):
    from .tasks_brief import read, stories

    rows = inventory(client, cfg, now)
    good = [row for row in rows if row[-1]]
    today = now.date().isoformat()
    slots = read(client, "calendar")
    tasks = [(row[1], v) for row in good for v in row[2].get("commitments", [])]
    opened = [(name, v) for name, v in tasks if v["state"] == "open"]
    dated = sorted(
        [(v["due_on"], name, v) for name, v in opened if v.get("due_on")],
        key=lambda it: (it[0], it[1]),
    )
    late = [it for it in dated if it[0] < today]
    done = sum(v["state"] == "done" for _, v in tasks)
    title = f"<b>Радар проектов</b> · {WEEKDAYS[now.weekday()]}, {day_label(today)} {now.year}"
    check = f"Проверено проектов {len(good)} из {len(rows)}"
    if good:
        check += f" · {max(v[3] for v in good):%d.%m в %H:%M}"
    blocks = [
        title + "\n<i>" + check + " · время московское</i>",
        "Последняя отправленная сводка · "
        + calendar.last_issue(client, now)
        + "\nСледующая сверка · "
        + calendar.next_slot(slots, "poll", now)
        + "\nСледующая сводка · "
        + calendar.next_slot(slots, "brief", now, after_issue=True),
    ]
    if good:
        blocks.append(
            f"{CUSTOM} <b>По проверенным проектам</b>\nПринято {done} · открыто {len(opened)} · просрочено {len(late)}."
        )
    if len(good) < len(rows):
        blocks.append(
            "Свежих данных нет · "
            + ", ".join(esc(row[1], 60) for row in rows if not row[-1])
            + "."
        )
    if dated:
        due, name, v = dated[0]
        diff = (date.fromisoformat(due) - now.date()).days
        heading = (
            "Просрочено" if diff < 0 else "На сегодня" if not diff else "Ближайший срок"
        )
        next_step = next(
            (
                row[2].get("next_action", {}).get("label")
                for row in good
                if row[1] == name
            ),
            "",
        )
        focus = f"<b>{heading} · {day_label(due)}</b>\n{esc(name, 60)} — {esc(v['label'], 95)}."
        if next_step:
            focus += "\n" + esc(next_step, 150)
        blocks.append(focus)
    elif good:
        blocks.append("Следующий срок по проверенным обязательствам пока не назначен.")
    if rows:
        details = "\n\n".join(project_line(row) for row in rows[:6])
        if len(rows) > 6:
            details += f"\nЕщё проектов · {len(rows) - 6}."
        blocks.append(
            "<b>Что сделано и где продолжить</b>\n<blockquote expandable>"
            + details
            + "</blockquote>"
        )
    if pitches is None:
        _, pitches = stories(client, now, "daily")
    for i, idea in enumerate(pitches[:2], 1):
        block = f"<b>{'Тема для Telegram' if i == 1 else 'Ещё одна тема'}</b>\n<b>{esc(idea['title'], 125)}</b>"
        if idea.get("why"):
            block += "\n" + esc(idea["why"], 155)
        if idea.get("action"):
            block += "\n<i>Первый шаг</i> · " + esc(idea["action"], 150)
        if ref := source_link(idea):
            block += "\nИсточник · " + ref
        blocks.append(block)
    source_lines = []
    for key, label in (("last30", "Last30Days"), ("reddit", "Reddit Radar")):
        state = read(client, key)
        data = state.get("data", {})
        stamp = data.get("edition", "")
        info = calendar.moment(stamp) if stamp else "дата неизвестна"
        line = f"<b>{label}</b> · выпуск {info}"
        if key == "last30" and data.get("coverage"):
            line += " · запросов выполнено " + esc(data["coverage"], 10)
        observed = calendar.moment(state.get("success")) or "ещё не проверен"
        line += "\nСверен " + observed
        if key == "last30":
            line += ". Следующий сбор · " + calendar.next_slot(slots, "last30", now)
        else:
            line += ". Следующая публикация Broad — вручную, дата неизвестна."
            if stamp:
                value = datetime.fromisoformat(stamp)
                publication = (
                    value.astimezone(calendar.MSK).date()
                    if value.tzinfo
                    else value.date()
                )
                age = (now.date() - publication).days
                if age > 0:
                    line += f" Возраст выпуска · {age} дн."
        if state.get("error") or not state.get("success"):
            line += " · сейчас источник недоступен"
        from .tasks_editorial import feed_items
        entries = feed_items(client, key, pitches)
        if entries and not state.get("error"):
            item = entries[0]
            link = html.escape(sources.url_key(item["url"]), quote=True)
            line += f'\nВ подборке · <a href="{link}">{esc(item["title"], 100)}</a>'
        source_lines.append(line)
    blocks.append("<b>Что прочитал Бенька</b>\n" + "\n".join(source_lines))
    plans = read(client, "editorial").get("data", {}).get("plans", [])
    for p in plans[:3]:
        if p.get("date") == today:
            blocks.append("<b>В плане на сегодня</b> · " + esc(p["label"], 140))
    blocks.append(
        "<i>Выбери дело или тему внизу. Для поста пришли «Мой пример: …». Позже можно написать «мой черновик» или «собери HackerNoon».</i>"
    )
    # Fit whole sections. Never truncate inside a Unicode character, an entity or a link.
    while units("\n\n".join(blocks)) > 4000:
        details = next(
            (i for i, b in enumerate(blocks) if "<blockquote expandable>" in b), None
        )
        if details is not None and "\n\n" in blocks[details]:
            blocks[details] = (
                blocks[details].rsplit("\n\n", 1)[0]
                + "\nОстальные проекты — по запросу.</blockquote>"
            )
        else:
            blocks.pop(-2)
    return "\n\n".join(blocks), pitches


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
