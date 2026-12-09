"""
Telegram posting helpers for inbox-email poll batches and digests.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from html import escape, unescape
from zoneinfo import ZoneInfo

import aiohttp

from models import DigestPrepResult, EmailEvent, ModelMeta, PollPrepResult

logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
SUPERGROUP_ID = int(os.environ["EMAIL_DIGEST_SUPERGROUP_ID"])
TOPIC_ID = int(os.environ["EMAIL_DIGEST_TOPIC_ID"])
TIMEZONE = ZoneInfo(os.environ.get("EMAIL_DIGEST_TIMEZONE", "Europe/Moscow"))
DISPLAY_NAME = os.environ.get("EMAIL_DIGEST_DISPLAY_NAME", "Inbox Email").strip() or "Inbox Email"
MORNING_TITLE = os.environ.get("EMAIL_DIGEST_MORNING_TITLE", "Morning brief").strip() or "Morning brief"
INTERVAL_TITLE = os.environ.get("EMAIL_DIGEST_INTERVAL_TITLE", "Regular digest").strip() or "Regular digest"
EDITORIAL_TITLE = os.environ.get("EMAIL_DIGEST_EDITORIAL_TITLE", "Evening editorial").strip() or "Evening editorial"

BASE_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"
MAX_MSG_LEN = 3900

_ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre"}
_TAG_RE = re.compile(r"<(/?)(\w+)([^>]*)>", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+")
_REPLY_PREFIX_RE = re.compile(r"^\s*(?:(?:re|fw|fwd)\s*:\s*)+", re.IGNORECASE)
_FORWARDED_META_RE = re.compile(r"(?im)^\s*(?:from|sent|to|subject|от|отправлено|кому|тема)\s*:\s*.*$")
_INLINE_META_RE = re.compile(
    r"(?is)\b(?:from|sent|to|subject|от|отправлено|кому|тема)\s*:\s*.*?(?=(?:\b(?:from|sent|to|subject|от|отправлено|кому|тема)\s*:|$))"
)
_SEPARATOR_RE = re.compile(r"[_-]{6,}")
_TIME_SLOT_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\b")
_MODEL_LABELS = {
    "agentmail-direct": "без LLM",
    "openclaw": "GPT-5.5",
    "gpt-5.5": "GPT-5.5",
    "claude-sonnet-4-5": "Claude Sonnet 4.5",
    "claude-haiku-4.5": "Claude Haiku 4.5",
    "gemini-2.0-flash": "Gemini 2.0 Flash",
}
_TIER_LABELS = {
    "primary": "OpenClaw primary",
    "smart": "OmniRoute smart",
    "medium": "OmniRoute medium",
    "light": "OmniRoute light",
}
_COMPLEXITY_LABELS = {
    "simple": "простая",
    "standard": "обычная",
    "complex": "сложная",
    "template": "шаблонный обзор",
}
_MEMORY_MODE_LABELS = {
    "memory": "память: включена",
    "mailbox-window": "контекст: окно почты",
    "no-memory": "память: без memory-файлов",
}
def _sanitize_html(text: str) -> str:
    def _replace(match: re.Match) -> str:
        slash, tag = match.group(1), match.group(2).lower()
        if tag not in _ALLOWED_TAGS:
            return ""
        return f"<{slash}{tag}>"

    return _TAG_RE.sub(_replace, text)


def _fmt_window(start: datetime, end: datetime) -> str:
    local_start = start.astimezone(TIMEZONE)
    local_end = end.astimezone(TIMEZONE)
    return f"{local_start:%H:%M}–{local_end:%H:%M} {TIMEZONE.key}"


def _fmt_clock(value: str | None) -> str:
    if not value:
        return "--:--"
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return "--:--"
    return dt.astimezone(TIMEZONE).strftime("%H:%M")


def _model_line(meta: ModelMeta) -> str:
    route = _TIER_LABELS.get(meta.tier.strip() or "primary", meta.tier.strip() or "primary")
    label = (meta.model_label or _MODEL_LABELS.get(meta.model_id) or meta.model_id).strip()
    if meta.model_id == "agentmail-direct":
        route = "прямой рендер"
    if label == "OpenClaw Agent":
        label = "GPT-5.5"
    parts = [f"маршрут: {route}", f"модель: {label or 'неизвестно'}"]
    if meta.provider_fallback:
        parts.append("резервная модель")
    if meta.local_fallback:
        parts.append("локальный fallback")
    if meta.score_pct is not None:
        parts.append(f"контекст: {meta.score_pct}%")
    if meta.complexity:
        parts.append(f"сложность: {_COMPLEXITY_LABELS.get(meta.complexity, meta.complexity)}")
    if meta.memory_mode:
        parts.append(_MEMORY_MODE_LABELS.get(meta.memory_mode, f"контекст: {meta.memory_mode}"))
    return f"<i>{' · '.join(parts)}</i>"


def _event_line(event: EmailEvent) -> str:
    sender = event.from_name or event.from_email or event.sender_domain or "Unknown sender"
    categories = ", ".join(escape(item) for item in event.categories[:3]) or "mail"
    attachment = ""
    if event.has_attachments:
        attachment = f" · вложения: {event.attachment_count}"
    return (
        f"• <b>{escape(sender)}</b> — {escape(event.subject)}\n"
        f"{escape(event.summary)}\n"
        f"<i>{categories}{attachment}</i>"
    )


def render_poll_batch(result: PollPrepResult, *, window_start: datetime, window_end: datetime) -> str:
    lines = [
        f"📬 <b>{escape(DISPLAY_NAME)}</b> | {_fmt_window(window_start, window_end)}",
        (
            f"• Всего писем в окне: <b>{result.messages_scanned}</b>; "
            f"новых тредов: <b>{result.threads_selected}</b> из <b>{result.threads_considered}</b>; "
            f"low-signal: <b>{result.low_signal_count}</b>."
        ),
    ]
    if result.batch_lead:
        lines.append("")
        lines.append("<b>Коротко</b>")
        lines.extend(f"• {escape(item)}" for item in result.batch_lead)

    if result.publish_events:
        lines.append("")
        lines.append("<b>Новые письма</b>")
        for idx, event in enumerate(result.publish_events):
            if idx:
                lines.append("")
            lines.append(_event_line(event))

    lines.append("")
    lines.append(_model_line(result.model_meta))
    return _sanitize_html("\n".join(lines).strip())


def _highlight_events(document: DigestPrepResult, events: list[EmailEvent]) -> list[EmailEvent]:
    by_id = {event.event_id: event for event in events}
    selected: list[EmailEvent] = [by_id[event_id] for event_id in document.important_event_ids if event_id in by_id]
    if selected:
        return selected[:5]
    return sorted(events, key=lambda item: item.importance, reverse=True)[:5]


def render_digest(document: DigestPrepResult, events: list[EmailEvent], *, window_start: datetime, window_end: datetime) -> str:
    lines = [
        f"📮 <b>{escape(document.title)}</b> | {escape(document.period_label or _fmt_window(window_start, window_end))}",
        f"• Окно: {_fmt_window(window_start, window_end)}",
        f"• Сигналов в derived buffer: <b>{len(events)}</b>",
    ]

    if document.lead:
        lines.append("")
        lines.append("<b>Главное</b>")
        lines.extend(f"• {escape(item)}" for item in document.lead)

    if document.themes:
        lines.append("")
        lines.append("<b>Темы</b>")
        lines.extend(f"• {escape(item)}" for item in document.themes)

    highlights = _highlight_events(document, events)
    if highlights:
        lines.append("")
        lines.append("<b>Ключевые треды</b>")
        for idx, event in enumerate(highlights):
            if idx:
                lines.append("")
            lines.append(_event_line(event))

    if document.actions:
        lines.append("")
        lines.append("<b>Действия</b>")
        lines.extend(f"• {escape(item)}" for item in document.actions)

    if document.watchpoints:
        lines.append("")
        lines.append("<b>Watchpoints</b>")
        lines.extend(f"• {escape(item)}" for item in document.watchpoints)

    if document.low_signal_recap:
        lines.append("")
        lines.append(f"<b>Low signal</b>\n• {escape(document.low_signal_recap)}")

    lines.append("")
    lines.append(_model_line(document.model_meta))
    return _sanitize_html("\n".join(lines).strip())


def _compact_text(value: str | None, *, limit: int) -> str:
    text = unescape(str(value or ""))
    text = text.replace("\xa0", " ").replace("\u200c", " ").replace("&zwnj;", " ")
    text = _URL_RE.sub("", text)
    text = " ".join(text.split())
    if not re.search(r"[A-Za-zА-Яа-я0-9]", text):
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _clean_subject(subject: str | None) -> str:
    value = _compact_text(subject, limit=180)
    value = _REPLY_PREFIX_RE.sub("", value).strip()
    value = re.sub(r"^(?:\[[^\]]+\]\s*)+", "", value)
    value = re.sub(r"^[^\wА-Яа-я0-9]+", "", value)
    value = re.sub(r"[\s:;,.]+$", "", value)
    return value.strip()


def _clean_preview_text(value: str | None, *, limit: int) -> str:
    text = str(value or "")
    text = _FORWARDED_META_RE.sub(" ", text)
    text = _INLINE_META_RE.sub(" ", text)
    text = _SEPARATOR_RE.sub(" ", text)
    return _compact_text(text, limit=limit)


def _normalized_compare(value: str) -> str:
    return re.sub(r"[^a-zа-я0-9]+", "", value.lower())


def _ensure_sentence(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    if text[-1] in ".!?…":
        return text
    return text + "."


def _capitalize_first(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    return text[:1].upper() + text[1:]


def _lowercase_first(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    return text[:1].lower() + text[1:]


def _normalize_sender_text(value: str | None) -> str:
    sender = _compact_text(value, limit=160)
    if not sender:
        return "Unknown sender"
    sender = re.sub(r"(?<=[A-Za-zА-Яа-я])(?=(?:от имени|От имени))", " ", sender)
    sender = re.sub(r"(?<=[a-zа-я])(?=[A-ZА-Я])", " ", sender)
    sender = re.sub(r"(?<=[A-ZА-Я])(?=[A-ZА-Я][a-zа-я])", " ", sender)
    sender = re.sub(r"\bОт имени\b", "от имени", sender)
    sender = re.sub(r"\s+", " ", sender).strip()
    return sender or "Unknown sender"


def _is_work_email_topic(topic_name: str | None) -> bool:
    topic = str(topic_name or "").strip().lower()
    if topic:
        return topic == "work-email"
    display = DISPLAY_NAME.strip().lower()
    return display in {"work email", "work-email"}


def _strip_greeting(text: str) -> str:
    return re.sub(r"^(?:коллеги|добрый день|доброе утро|добрый вечер)[,.!\s]+", "", text, flags=re.IGNORECASE).strip()


def _strip_addressee(text: str) -> str:
    return re.sub(r"^(?:[А-ЯA-Z][а-яa-z-]+(?:\s+[А-ЯA-Z][а-яa-z-]+)?)[,:]\s*", "", text).strip()


def _strip_copy_block(text: str) -> str:
    text = str(text or "")
    cleaned = re.sub(
        r"(?is)\bкопия\s*:\s*.*?(?=(?:коллеги|добрый день|доброе утро|добрый вечер|уважаемые|денис[,!\s]|$))",
        " ",
        text,
    )
    cleaned = re.sub(
        r"(?is)\bcc\s*:\s*.*?(?=(?:hello|hi|dear|коллеги|добрый день|доброе утро|добрый вечер|$))",
        " ",
        cleaned,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _compact_clauses(text: str, *, limit: int = 170) -> str:
    cleaned = _strip_addressee(_strip_greeting(_strip_copy_block(text)))
    parts = [part.strip(" ,;") for part in re.split(r"[!?]+|\.(?=\s|$)", cleaned) if part.strip(" ,;")]
    if not parts:
        return _compact_text(cleaned, limit=limit)
    summary = parts[0]
    if len(parts) > 1 and len(summary) < limit - 40:
        summary = f"{summary}; {parts[1]}"
    return _ensure_sentence(_capitalize_first(_compact_text(summary, limit=limit)))


def _extract_subject_date_range(subject: str) -> str:
    match = re.search(r"(\d{1,2}\s*[-–]\s*\d{1,2}\s+[А-Яа-яA-Za-z]+)", subject)
    if not match:
        return ""
    return re.sub(r"\s*[-–]\s*", "–", match.group(1).strip())


def _calendar_title(subject: str) -> str:
    title = subject
    if ":" in title:
        title = title.split(":", 1)[1].strip()
    title = re.sub(r"\s+@\s+Weekly.*$", "", title, flags=re.IGNORECASE).strip()
    title = re.sub(r"\s+@\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b.*$", "", title, flags=re.IGNORECASE).strip()
    title = re.sub(r"\s*\([^)]+@[^)]+\)\s*$", "", title).strip()
    return _clean_subject(title)


def _calendar_message_summary(subject: str) -> str:
    title = _calendar_title(subject)
    if not title:
        return "Обновлён инвайт на встречу."
    return f"Обновлён инвайт на встречу «{title}»."


def _calendar_update_summary(subject: str) -> str:
    title = _calendar_title(subject)
    if not title:
        return "обновлён или переотправлен инвайт на встречу."
    return f"Обновлён или переотправлен инвайт на встречу «{title}»."


def _vacation_summary(subject: str, preview: str) -> str:
    date_range = _extract_subject_date_range(subject)
    contact_hint = ""
    preview_lower = preview.lower()
    if "срочн" in preview_lower and ("телефон" in preview_lower or "звон" in preview_lower):
        contact_hint = "по срочным вопросам лучше звонить"
    teams_hint = ""
    if "vk teams" in preview_lower:
        teams_hint = "в VK Teams будет появляться нерегулярно"

    parts: list[str] = []
    if date_range:
        parts.append(f"будет в отпуске {date_range}")
    else:
        parts.append("сообщил об отпуске")
    if contact_hint:
        parts.append(contact_hint)
    if teams_hint:
        parts.append(teams_hint)
    return _ensure_sentence(_capitalize_first("; ".join(parts)))


def _extract_project_code(text: str) -> str:
    match = re.search(r"\b(?:ПР|PR)[-\s]?\d{2,6}\b", text, flags=re.IGNORECASE)
    if not match:
        return ""
    value = match.group(0).upper().replace(" ", "-")
    if value.startswith("PR"):
        return value
    return value.replace("ПР", "ПР")


def _extract_role_label(text: str) -> str:
    role_patterns = [
        (r"\b(?:бизнес[-\s]?аналитик|business analyst|системн(?:ый|ого)? аналитик|аналитик)\b", "аналитик"),
        (r"\b(?:разработчик|developer|backend|frontend|fullstack)\b", "разработчик"),
        (r"\b(?:qa|qc|тестировщик)\b", "тестировщик"),
        (r"\b(?:devops)\b", "DevOps"),
        (r"\b(?:архитектор|architect)\b", "архитектор"),
        (r"\b(?:pm|project manager|менеджер проекта|руководитель проекта)\b", "менеджер проекта"),
        (r"\b(?:дизайнер|designer)\b", "дизайнер"),
    ]
    lowered = text.lower()
    for pattern, label in role_patterns:
        if re.search(pattern, lowered, flags=re.IGNORECASE):
            return label
    return ""


def _resource_request_summary(subject: str, preview: str) -> str:
    haystack = " ".join([subject, preview])
    lowered = haystack.lower()
    if not any(token in lowered for token in ["ресурс", "ресурсы", "требуется", "нужен", "нужна", "нужны", "аналитик", "разработчик", "тестировщик"]):
        return ""
    project_code = _extract_project_code(haystack)
    role_label = _extract_role_label(haystack)
    if project_code and role_label:
        return f"Запрос на усиление команды по {project_code}: требуется {role_label}."
    if role_label:
        return f"Запрос на усиление команды: требуется {role_label}."
    if project_code:
        return f"Запрос по ресурсам для {project_code}."
    return ""


def _contains_any(text: str, tokens: list[str]) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in tokens)


def _issue_signal_tokens() -> list[str]:
    return ["сломан", "сломано", "что сломано", "неясно", "не понятно", "непонятно", "разрыв", "issue", "problem", "bug"]


def _approval_signal_tokens() -> list[str]:
    return ["соглас", "утверд", "approve", "approval", "подтверд", "confirm"]


def _followup_signal_tokens() -> list[str]:
    return [
        "follow up",
        "follow-up",
        "followup",
        "reply before",
        "please reply",
        "нужен ответ",
        "просим ответить",
        "ждем",
        "ждём",
        "статус",
        "status",
        "напомин",
        "повторно",
    ]


def _informational_signal_tokens() -> list[str]:
    return [
        "updated invitation",
        "google calendar",
        "яндекс.календарь",
        "out of office",
        "ooo",
        "отпуск",
        "в отпуске",
        "vacation",
        "fyi",
        "для информации",
        "получили премию",
        "award",
        "технические работы",
        "плановые работы",
        "информируем",
        "уведомляем",
    ]


def _resolution_signal_tokens() -> list[str]:
    return [
        "можно двигаться дальше",
        "можно продолжать",
        "вопрос закрыт",
        "закрыт",
        "закрыли",
        "решили",
        "договорились",
        "согласовали",
        "готово",
        "готов",
        "отправил",
        "отправили",
        "направил",
        "направили",
        "подписан",
        "подписали",
        "принято",
        "учли",
        "в силе",
    ]


def _has_time_or_day_signal(text: str) -> bool:
    lowered = text.lower()
    if _TIME_SLOT_RE.search(lowered):
        return True
    day_tokens = [
        "сегодня",
        "завтра",
        "послезавтра",
        "понедельник",
        "вторник",
        "сред",
        "четверг",
        "пятниц",
        "суббот",
        "воскресень",
    ]
    return any(token in lowered for token in day_tokens)


def _preview_has_explicit_resource_need(preview: str) -> bool:
    lowered = preview.lower()
    need_tokens = ["требуется", "нужен", "нужна", "нужны", "ищем", "выделить", "подключить"]
    role_tokens = ["ресурс", "ресурсы", "аналитик", "разработчик", "тестировщик", "qa", "devops", "архитектор", "дизайнер"]
    return any(token in lowered for token in need_tokens) and any(token in lowered for token in role_tokens)


def _looks_like_meeting_coordination(subject: str, preview: str) -> bool:
    lowered = " ".join([subject, preview]).lower()
    if any(token in lowered for token in ["updated invitation", "google calendar", "яндекс.календарь"]):
        return False
    if _preview_has_explicit_resource_need(preview):
        return False

    schedule_tokens = [
        "встреч",
        "встрет",
        "созвон",
        "слот",
        "окно",
        "перенес",
        "перенос",
        "начнем",
        "начнём",
        "в силе",
        "удобно",
        "подойдет",
        "подойдёт",
        "сможет",
        "смогут",
        "после",
        "до",
    ]
    if not any(token in lowered for token in schedule_tokens):
        return False
    return _has_time_or_day_signal(preview)


def _meeting_coordination_summary(subject: str, preview: str, *, limit: int) -> str:
    if not _looks_like_meeting_coordination(subject, preview):
        return ""
    return _compact_clauses(preview, limit=limit)


def _meeting_coordination_action_hint(subject: str, preview: str) -> str:
    if not _looks_like_meeting_coordination(subject, preview):
        return ""

    lowered = " ".join([subject, preview]).lower()
    if "?" in preview or any(token in lowered for token in ["удобно", "подтверд", "confirm", "можете", "сможете"]):
        return "стоит подтвердить финальное время встречи"
    if " или " in lowered and _has_time_or_day_signal(preview):
        return "стоит зафиксировать финальный слот встречи"
    return ""


def _work_email_preview_intent(subject: str, preview: str) -> str:
    if not preview:
        return ""
    if _preview_has_explicit_resource_need(preview):
        return "resource"
    if _looks_like_meeting_coordination(subject, preview):
        return "schedule"
    if _contains_any(preview, _issue_signal_tokens()):
        return "issue"
    if _contains_any(preview, _approval_signal_tokens()):
        return "approval"
    if _contains_any(preview, _followup_signal_tokens()):
        return "followup"
    if _contains_any(preview, _informational_signal_tokens()):
        return "info"
    if _contains_any(preview, _resolution_signal_tokens()):
        return "resolution"
    return ""


def _work_email_preview_summary(subject: str, preview: str, *, limit: int) -> str:
    intent = _work_email_preview_intent(subject, preview)
    if not intent:
        return ""
    if intent == "resource":
        return _resource_request_summary(subject, preview) or _compact_clauses(preview, limit=limit)
    if intent == "schedule":
        return _meeting_coordination_summary(subject, preview, limit=limit)
    if intent == "issue":
        if subject and _contains_any(subject, _issue_signal_tokens()):
            return _ensure_sentence(subject)
        return _compact_clauses(preview, limit=limit)
    if intent == "info" and "отпуск" in " ".join([subject, preview]).lower():
        return _vacation_summary(subject, preview)
    return _compact_clauses(preview, limit=limit)


def _work_email_preview_bucket(subject: str, preview: str) -> str:
    intent = _work_email_preview_intent(subject, preview)
    if not intent:
        return ""
    if intent in {"resource", "issue", "approval", "followup"}:
        return "react"
    if intent == "schedule":
        return "react" if _meeting_coordination_action_hint(subject, preview) else "info"
    return "info"


def _work_email_action_hint(subject: str, preview: str) -> str:
    lowered = " ".join([subject, preview]).lower()
    preview_intent = _work_email_preview_intent(subject, preview)
    if preview_intent == "schedule":
        return _meeting_coordination_action_hint(subject, preview)
    if preview_intent == "resource":
        if "срочно" in lowered:
            return "нужно быстро ответить, кого можно выделить или как закрыть запрос"
        return "нужно ответить, кого можно выделить или как закрыть запрос"
    if preview_intent == "issue":
        return "нужно уточнить, что именно сломано и где разрыв"
    if preview_intent == "approval":
        return "нужно дать согласование или подтверждение"
    if preview_intent == "followup":
        return "нужно вернуться с ответом или статусом"
    if preview_intent == "info" and "отпуск" in lowered:
        return "нужно учесть отсутствие в планировании и срочных коммуникациях"
    if preview_intent in {"info", "resolution"}:
        return ""

    meeting_hint = _meeting_coordination_action_hint(subject, preview)
    if meeting_hint:
        return meeting_hint

    resource_summary = _resource_request_summary(subject, preview)
    if resource_summary:
        if "срочно" in lowered:
            return "нужно быстро ответить, кого можно выделить или как закрыть запрос"
        return "нужно ответить, кого можно выделить или как закрыть запрос"

    if "updated invitation" in lowered:
        return "стоит сверить время, участников и актуальность встречи"

    if "отпуск" in lowered:
        return "нужно учесть отсутствие в планировании и срочных коммуникациях"

    if any(token in lowered for token in ["follow up", "follow-up", "followup", "напомин", "повторно"]):
        return "нужно вернуться с ответом или статусом"

    issue_tokens = ["сломан", "сломано", "что сломано", "неясно", "не понятно", "непонятно", "разрыв", "issue", "problem", "bug"]
    if any(token in lowered for token in issue_tokens):
        return "нужно уточнить, что именно сломано и где разрыв"

    if any(token in lowered for token in ["соглас", "утверд", "approve", "approval", "подтверд", "confirm"]):
        return "нужно дать согласование или подтверждение"

    if any(token in lowered for token in ["срочно", "deadline", "дедлайн", "reply before", "please reply", "ждем", "ждём", "просим ответить", "нужен ответ"]):
        return "нужен быстрый ответ или статус"

    return ""


def _work_email_base_summary(message: dict, *, limit: int) -> str:
    subject = _clean_subject(str(message.get("subject") or ""))
    preview = _clean_preview_text(_strip_copy_block(message.get("preview")), limit=260)
    lowered = " ".join([subject, preview]).lower()
    preview_summary = _work_email_preview_summary(subject, preview, limit=limit)
    if preview_summary:
        return preview_summary
    if subject and any(token in lowered for token in ["что сломано", "неясно", "не понятно", "непонятно", "разрыв", "follow up", "follow-up", "followup"]):
        return _ensure_sentence(subject)
    return _important_summary(message, limit=limit)


def _work_email_story_bucket(message: dict) -> str:
    subject = _clean_subject(str(message.get("subject") or ""))
    preview = _clean_preview_text(_strip_copy_block(message.get("preview")), limit=260)
    lowered = " ".join([subject, preview]).lower()

    info_tokens = [
        "updated invitation",
        "google calendar",
        "яндекс.календарь",
        "out of office",
        "ooo",
        "отпуск",
        "в отпуске",
        "vacation",
        "fyi",
        "для информации",
        "получили премию",
        "award",
    ]
    if any(token in lowered for token in info_tokens):
        return "info"

    preview_bucket = _work_email_preview_bucket(subject, preview)
    if preview_bucket:
        return preview_bucket

    if _resource_request_summary(subject, preview):
        return "react"

    react_tokens = [
        "follow up",
        "follow-up",
        "followup",
        "reply before",
        "please reply",
        "нужен ответ",
        "просим ответить",
        "ждем",
        "ждём",
        "срочно",
        "deadline",
        "дедлайн",
        "что сломано",
        "сломано",
        "неясно",
        "не понятно",
        "непонятно",
        "разрыв",
        "issue",
        "problem",
        "bug",
        "ошибка",
        "проблем",
        "инцидент",
        "соглас",
        "утверд",
        "approve",
        "approval",
        "подтверд",
        "confirm",
        "статус",
        "status",
    ]
    if any(token in lowered for token in react_tokens):
        return "react"

    return "info"


def _append_next_step(summary: str, next_step: str, *, limit: int) -> str:
    base_summary = summary.strip()
    step = next_step.strip().rstrip(".!?…")
    if not base_summary or not step:
        return base_summary

    normalized_summary = _normalized_compare(base_summary)
    normalized_step = _normalized_compare(step)
    if normalized_summary and normalized_step and normalized_step in normalized_summary:
        return base_summary

    combined = _ensure_sentence(f"{base_summary.rstrip('.!?…')}; {_lowercase_first(step)}")
    if len(combined) <= limit:
        return combined

    fallback = _ensure_sentence(f"{base_summary.rstrip('.!?…')}. {_capitalize_first(step)}")
    if len(fallback) <= limit:
        return fallback

    return base_summary


def _message_summary(message: dict, *, limit: int = 170) -> str:
    subject = _clean_subject(str(message.get("subject") or ""))
    snippet = _clean_preview_text(_strip_copy_block(message.get("preview")), limit=limit)
    lowered = " ".join([subject, snippet]).lower()
    if "updated invitation" in lowered:
        return _calendar_message_summary(subject)
    resource_summary = _resource_request_summary(subject, snippet)
    if resource_summary:
        return resource_summary
    if not subject and not snippet:
        return "(no subject)"
    if not subject:
        return _ensure_sentence(snippet)
    if not snippet:
        return _ensure_sentence(subject)

    clause_summary = _compact_clauses(snippet, limit=limit)
    normalized_subject = _normalized_compare(subject)
    normalized_snippet = _normalized_compare(snippet)
    normalized_clause = _normalized_compare(clause_summary)
    if not normalized_snippet:
        return _ensure_sentence(subject)
    if normalized_subject and (normalized_snippet in normalized_subject or normalized_subject in normalized_snippet):
        return _ensure_sentence(subject)
    if clause_summary:
        if normalized_subject and (normalized_clause in normalized_subject or normalized_subject in normalized_clause):
            return clause_summary
        if len(subject) <= 90:
            combined = _ensure_sentence(f"{subject}: {_lowercase_first(clause_summary)}")
            if len(combined) <= limit:
                return combined
        return clause_summary
    if len(normalized_subject) < 14:
        return _ensure_sentence(snippet)
    return _ensure_sentence(f"{subject}. {snippet}")


def _story_summary(message: dict, *, topic_name: str = "", limit: int = 170) -> str:
    if not _is_work_email_topic(topic_name):
        if "отпуск" in str(message.get("subject") or "").lower():
            return _important_summary(message, limit=limit)
        return _message_summary(message, limit=limit)

    subject = _clean_subject(str(message.get("subject") or ""))
    preview = _clean_preview_text(_strip_copy_block(message.get("preview")), limit=260)
    summary = _work_email_base_summary(message, limit=limit)
    action_hint = _work_email_action_hint(subject, preview)
    return _append_next_step(summary, action_hint, limit=limit)


def _important_summary(message: dict, *, limit: int = 170) -> str:
    subject = _clean_subject(str(message.get("subject") or ""))
    preview = _clean_preview_text(_strip_copy_block(message.get("preview")), limit=260)
    lowered = " ".join([subject, preview]).lower()

    if "updated invitation" in lowered:
        return _calendar_update_summary(subject)
    if "отпуск" in lowered:
        return _vacation_summary(subject, preview)
    resource_summary = _resource_request_summary(subject, preview)
    if resource_summary:
        return resource_summary
    if preview:
        return _compact_clauses(preview, limit=limit)
    return _message_summary(message, limit=limit)


def _ru_plural(count: int, one: str, few: str, many: str) -> str:
    rem100 = count % 100
    rem10 = count % 10
    if rem10 == 1 and rem100 != 11:
        return one
    if rem10 in {2, 3, 4} and rem100 not in {12, 13, 14}:
        return few
    return many


def _message_story_key(message: dict) -> str:
    subject = _clean_subject(str(message.get("subject") or ""))
    normalized_subject = _normalized_compare(subject)
    if len(normalized_subject) >= 10:
        return normalized_subject
    summary = _message_summary(message, limit=120)
    normalized_summary = _normalized_compare(summary)
    if normalized_summary:
        return normalized_summary
    sender = _normalize_sender_text(message.get("sender_display"))
    return f"{_normalized_compare(sender)}:{_fmt_clock(str(message.get('timestamp') or ''))}"


def _story_repeat_suffix(message: dict) -> str:
    count = int(message.get("_story_count") or 1)
    if count <= 1:
        return ""
    return f" В окне: ещё {count - 1} похожих {_ru_plural(count - 1, 'письмо', 'письма', 'писем')}."


def _storyline_messages(messages: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    ordered: list[dict] = []
    for message in messages:
        key = _message_story_key(message)
        sender = _normalize_sender_text(message.get("sender_display"))
        if key not in grouped:
            item = dict(message)
            item["_story_key"] = key
            item["_story_count"] = 1
            item["_story_senders"] = {sender}
            grouped[key] = item
            ordered.append(item)
            continue
        entry = grouped[key]
        entry["_story_count"] = int(entry.get("_story_count") or 1) + 1
        story_senders = entry.get("_story_senders")
        if isinstance(story_senders, set):
            story_senders.add(sender)
        if message.get("has_attachments"):
            entry["has_attachments"] = True
            entry["attachment_count"] = max(
                int(entry.get("attachment_count") or 0),
                int(message.get("attachment_count") or 0),
            )
    for entry in ordered:
        story_senders = entry.get("_story_senders")
        if isinstance(story_senders, set):
            entry["_story_sender_count"] = len(story_senders)
    return ordered


def _story_line(message: dict, *, topic_name: str = "") -> list[str]:
    sender = _normalize_sender_text(message.get("sender_display"))
    timestamp = _fmt_clock(str(message.get("timestamp") or ""))
    summary_limit = 230 if _is_work_email_topic(topic_name) else 170
    summary = _story_summary(message, topic_name=topic_name, limit=summary_limit)
    # Keep the actual request and deadline together, even after a long preamble.
    for field in ("preview", "subject"):
        content = _clean_preview_text(message.get(field), limit=2000)
        decision = _DECISION.search(content)
        if decision and _decision_pending(_clean_subject(message.get("subject")),
                                          _clean_preview_text(message.get("preview"), limit=500)):
            clause = re.split(r"[!?\n]|\.(?:\s|$)", content[decision.start():], maxsplit=1)[0]
            subject = _clean_subject(message.get("subject"))
            if field == "preview" and subject and _normalized_compare(clause) not in _normalized_compare(subject):
                summary = _ensure_sentence(f"{subject} — {_compact_text(clause, limit=summary_limit)}")
            elif field == "subject":
                summary = _ensure_sentence(subject)
            break
    attachment = ""
    if message.get("has_attachments"):
        attachment = f" Вложения: {int(message.get('attachment_count') or 0)}."
    repeat_suffix = _story_repeat_suffix(message)
    return [f"• {timestamp} — <b>{escape(sender)}</b> — {escape(summary)}{escape(attachment)}{escape(repeat_suffix)}"]


_DECISION = re.compile(
    r"\b(?:(?<!не )нужно решение|требуется решение|просим (?:решить|ответить|согласовать)|"
    r"нужен ответ|please (?:reply|approve)|decision required)\b", re.I)
_PROMOTION = re.compile(
    r"\b(?:скидк\w*|распродаж\w*|промокод\w*|sale|discount|newsletter|дайджест)\b"
    r"|\d+\s*%\s*off\b|максимальн\w* бонус", re.I)
_HTML_NOTICE = re.compile(r"(?:can't|cannot|can’t) display HTML|view (?:this )?email in (?:your )?browser", re.I)


def _decision_pending(subject, preview):
    if re.search(r"решение (?:уже )?принято|решение больше не требуется|decision (?:already )?made",
                 preview, re.I):
        return False
    return bool(_DECISION.search(preview) or
                (_DECISION.search(subject) and _work_email_preview_intent(subject, preview) != "resolution"))


def _mail_bucket(message, work):
    subject = _clean_subject(message.get("subject"))
    preview = _clean_preview_text(message.get("preview"), limit=500)
    if _decision_pending(subject, preview):
        return "action"
    if work and _work_email_story_bucket(message) == "react":
        return "action"
    if message.get("is_low_signal") or (not work and
            (_PROMOTION.search(subject) or _HTML_NOTICE.search(preview))):
        return "background"
    return "info"


def render_mailbox_digest(
    *,
    digest_type: str,
    window_start: datetime,
    window_end: datetime,
    messages: list[dict],
    important_messages: list[dict],
    model_meta: ModelMeta,
    topic_name: str = "",
) -> str:
    work = _is_work_email_topic(topic_name)
    stories = _storyline_messages(messages)
    groups = {"action": [], "info": [], "background": []}
    for story in stories:
        groups[_mail_bucket(story, work)].append(story)

    window = _fmt_window(window_start, window_end).replace("Europe/Moscow", "МСК")
    edition = {"morning": " · утро", "editorial": " · итоги дня"}.get(digest_type, "")
    title = "Рабочая почта" if work else "Личная почта"
    lines = [f"{'💼' if work else '📬'} <b>{title}{edition}</b> · {escape(window)}",
             f"<i>Писем: {len(messages)} · сюжетов: {len(stories)}</i>"]
    if not stories:
        return "\n".join([*lines, "", "Новых писем за это окно не было."])

    for bucket, heading in [("action", "🔔 <b>Нужно реагировать</b>"),
                            ("info", "📌 <b>Для информации</b>")]:
        items = groups[bucket]
        if not items:
            continue
        lines.extend(["", heading])
        visible = items if bucket == "action" else items[:5]
        for message in visible:
            lines.extend(_story_line(message, topic_name=topic_name))
            lines.append("")
        if len(items) > len(visible):
            lines.append(f"<i>Других информационных сюжетов: {len(items) - len(visible)}.</i>")

    background = groups["background"]
    if background:
        names = list(dict.fromkeys(_normalize_sender_text(m.get("sender_display")) for m in background))
        senders = ", ".join(escape(name) for name in names[:4])
        more = f" и ещё {len(names) - 4}" if len(names) > 4 else ""
        lines.extend(["", "🗞 <b>Рассылки и фон</b>", f"Сюжетов: {len(background)} · {senders}{more}"])
    return "\n".join(lines).replace("\n\n\n", "\n\n").strip()


def _split_text(text: str) -> list[str]:
    if len(text.encode("utf-16-le")) // 2 <= MAX_MSG_LEN:
        return [text]

    chunks: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        block = paragraph + "\n\n"
        if len(block) > MAX_MSG_LEN:
            if current:
                chunks.append(current.strip())
                current = ""
            for start in range(0, len(block), MAX_MSG_LEN):
                chunks.append(block[start : start + MAX_MSG_LEN].strip())
            continue
        if len((current + block).encode("utf-16-le")) // 2 > MAX_MSG_LEN:
            if current:
                chunks.append(current.strip())
            current = block
        else:
            current += block
    if current.strip():
        chunks.append(current.strip())
    return chunks


def _apply_part_headers(chunks: list[str]) -> list[str]:
    if len(chunks) <= 1:
        return chunks
    total = len(chunks)
    return [f"<b>Часть {idx}/{total}</b>\n\n{chunk}" for idx, chunk in enumerate(chunks, start=1)]


async def post_html_message(text: str) -> bool:
    import asyncio
    import hashlib
    from functools import partial
    from benka_integrations.config import load_manifest
    from benka_integrations.delivery import send
    from benka_integrations.queue import connection
    from benka_integrations.tasks_telegram import transmit

    config = load_manifest()
    target = f"telegram:{SUPERGROUP_ID}:{TOPIC_ID}"
    client = connection(config)
    format_id = "mail-html-v1"
    for chunk in _apply_part_headers(_split_text(text)):
        digest = hashlib.sha256(chunk.encode()).hexdigest()
        identity = f"{os.environ['BENKA_RUN_ID']}:{target}:{digest}"
        await asyncio.to_thread(send, client, config, delivery_id=identity, target=target,
                                text=chunk, transport=partial(transmit, format_id=format_id),
                                format_id=format_id)
    return True
