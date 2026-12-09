"""Telegram inline choices on confirmed personal tasks issues."""

from __future__ import annotations

import asyncio
import re

from . import tasks_editorial as desk
from .config import load_manifest

PATTERN = re.compile(r"^bd:(\d{4}-\d{2}-\d{2}):(" + desk.PICK + r")$")


async def on_pick(update, context):
    from telegram import LinkPreviewOptions

    query = update.callback_query
    message = query.message
    match = PATTERN.fullmatch(query.data or "")
    if (
        not match
        or not getattr(message, "from_user", None)
        or message.from_user.id != context.bot.id
    ):
        await query.answer("Эта кнопка относится к исходной сводке.", show_alert=True)
        return
    session = {
        "PLATFORM": "telegram",
        "CHAT_ID": str(message.chat.id),
        "THREAD_ID": str(message.message_thread_id or ""),
        "USER_ID": str(query.from_user.id),
        "MESSAGE_ID": "callback:" + query.id,
    }.get
    day, card = match.groups()
    try:
        # The gateway receives callbacks outside a model session. The personal manifest
        # and the confirmed Telegram message are both checked before storing a choice.
        config = load_manifest("/run/benka/profiles/personal.json")
        reply, changed = await asyncio.to_thread(
            desk.operate,
            config,
            session,
            {"op": "select", "card": card, "day": day},
            expected_message=message.message_id,
        )
    except PermissionError:
        await query.answer(
            "Кнопка доступна владельцу в исходной теме.", show_alert=True
        )
        return
    except Exception:
        await query.answer(
            "Не удалось сохранить выбор. Попробуй ещё раз.", show_alert=True
        )
        return
    await query.answer("Выбрано" if changed else "Уже выбрано")
    if changed:
        await message.reply_text(
            reply,
            message_thread_id=message.message_thread_id,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )


def register_buttons(app, adapter):
    from telegram.ext import CallbackQueryHandler

    app.add_handler(CallbackQueryHandler(on_pick, pattern=PATTERN))
