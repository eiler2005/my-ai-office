"""Answer routine questions from the authenticated tasks topic against its own evidence."""

from __future__ import annotations

import re

from . import tasks_brief as brief
from .config import load_manifest
from .tasks_telegram import day_label

ALIASES = {
    "practicum": r"практикум\w*|practicum",
    "career-copilot": r"career[\s-]*copilot|карьер\w*\s+(?:ко)?пилот\w*|карьер\w*\s+копайлот\w*",
    "next-wave": r"next[\s-]+wave|некст\s+вейв",
    "ai-meets-reality": r"ai[\s-]+meets[\s-]+reality",
}


def intent(text, projects):
    value = " ".join((text or "").casefold().replace("ё", "е").split()).strip()
    if (
        not value
        or len(value) > 240
        or "://" in value
        or value.startswith(("/", "переслан", "[forward", "обсуди:"))
    ):
        return None
    if re.search(
        r"\b(?:опубликуй|отправь|сохрани|удали|перенеси|закрой|создай|добавь|запиши)\b",
        value,
    ):
        return None
    matches = []
    for key, name in projects.items():
        alias = "|".join(
            (
                re.escape(key),
                re.escape(name.casefold()),
                ALIASES.get(key, re.escape(key)),
            )
        )
        if re.search(r"(?<!\w)(?:" + alias + r")(?!\w)", value):
            matches.append(key)
    if len(matches) > 1:
        return None
    if re.search(
        r"\b(?:перепровер\w*|пересвер\w*|(?:проверь|сверь|проверить|обнови)\s+(?:заново|снова|сроки|статус|проект\w*|обязательств\w*))",
        value,
    ):
        view = "refresh"
    elif match := re.search(
        r"(?:разверни|раскрой|распиши|план)\s+(?:тему|темы|поста)\s*(?:№|номер)?\s*([1-9]\d?)\b",
        value,
    ):
        return {"job": "tasks-outline", "pick": int(match[1])}
    elif re.search(
        r"\b(?:выжимк\w*|сводк\w*|нового|покажи|выпуск\w*|дай)\b", value
    ) and re.search(r"last\s*30\s*days|last30|ласт30|reddit|реддит", value):
        view = "reddit" if re.search(r"reddit|реддит", value) else "last30"
    elif re.search(
        r"(?:дай|подбери|какие|покажи)\s+(?:две\s+)?(?:тем[ыау]|идеи)|(?:что|о чем)\s+(?:написать|писать)",
        value,
    ):
        view = "ideas"
    elif re.search(r"просроч\w*|просрочк\w*|опаздыва\w*", value):
        view = "overdue"
    elif re.search(
        r"\b(?:срок\w*|дедлайн\w*|статус\w*|обязательств\w*)\b|(?:что|как)\s+(?:там\s+)?(?:по\s+|с\s+)?проект\w*|что\s+(?:дальше|готово|сделано)",
        value,
    ):
        view = "status"
    else:
        return None
    # A named but unknown project must not receive the totals for all projects.
    if (
        not matches
        and view in {"status", "overdue", "refresh"}
        and re.search(r"(?:\s(?:в|у|для|по проекту)\s+)[a-zа-я]", value)
        and "проектах" not in value
    ):
        return None
    return {"job": "tasks-" + view, "project": matches[0] if matches else ""}


def project_answer(client, cfg, key, now):
    from .tasks_telegram import inventory

    (row,) = inventory(client, {**cfg, "projects": {key: cfg["projects"][key]}}, now)
    _, name, project, observed, fresh = row
    if not fresh:
        last = (
            f"Последняя сверка {observed:%d.%m %H:%M} МСК."
            if observed
            else "Первой сверки ещё не было."
        )
        return f"**{name}**\n{last} Текущие сроки требуют повторной сверки."
    items = project.get("commitments", [])
    opened = [v for v in items if v["state"] == "open"]
    dated = sorted((v for v in opened if v.get("due_on")), key=lambda v: v["due_on"])
    done = sorted(
        (v for v in items if v["state"] == "done"),
        key=lambda v: v.get("accepted_at") or "",
        reverse=True,
    )
    lines = [f"**{name}**"]
    for task in dated[:5]:
        date = task["due_on"]
        prefix = (
            "Просрочено"
            if date < now.date().isoformat()
            else "На сегодня"
            if date == now.date().isoformat()
            else "Срок"
        )
        lines.append(f"{prefix} **{day_label(date)}** · {task['label']}.")
    if not dated:
        lines.append(
            "У открытых обязательств пока нет срока."
            if opened
            else "Открытых обязательств в банке нет."
        )
    if action := project.get("next_action", {}).get("label"):
        lines.append("Следующий шаг · " + action)
    if done:
        lines.append(
            "Последний результат · " + (done[0].get("result_label") or done[0]["label"])
        )
    lines.append(f"Сверено по банку Radar {observed:%d.%m в %H:%M} МСК.")
    return "\n\n".join(lines)


def admission_hook(ctx):
    def handle(*, platform, source, message_id, text, **_):
        if (
            platform != "telegram"
            or not message_id
            or source.get("platform") != platform
        ):
            return None
        thread = str(source.get("thread_id") or "")
        if (ctx.get_config("surfaces") or {}).get(thread) != "tasks":
            return None
        path = ctx.get_config("manifest_path")
        if not path:
            return None
        session = {
            "PLATFORM": platform,
            "CHAT_ID": str(source.get("chat_id") or ""),
            "THREAD_ID": thread,
            "USER_ID": str(source.get("user_id") or ""),
            "MESSAGE_ID": str(message_id),
        }.get
        try:
            config = load_manifest(path)
            cfg = brief.authorize_topic(config, session)
        except PermissionError:
            return None
        from . import tasks_editorial as desk
        if editorial := desk.parse(text):
            try:
                reply, changed = desk.operate(config, session, editorial)
            except PermissionError:
                return {"action": "handled", "reply": "Редакционный режим в этом профиле выключен."}
            except Exception:
                return {"action": "handled", "reply": "Не удалось прочитать редакционную карточку. Повтори сообщение чуть позже."}
            # The note is durably saved before the normal Hermes writing turn starts.
            if (editorial["op"] == "note" and editorial.get("medium") == "telegram" and changed) or (
                editorial["op"] == "longread" and reply.startswith("Материалы для HackerNoon")
            ):
                return None
            return {"action": "handled", "reply": reply}
        args = intent(text, cfg["projects"])
        if not args:
            return None
        try:
            result = brief.from_chat(config, args, session)
        except Exception:
            return {
                "action": "handled",
                "reply": "Сейчас банк Radar недоступен. Попробуй запросить сверку позже.",
            }
        return {"action": "handled", "reply": result.get("text") or result["reply"]}

    return handle
