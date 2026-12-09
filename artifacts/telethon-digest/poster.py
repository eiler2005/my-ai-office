"""
Render and post structured digests to Telegram.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
from functools import partial
from html import escape
from urllib.parse import urlsplit

from benka_integrations import tasks_telegram
from benka_integrations.digest_html import _apply_part_headers, _split_text
from benka_integrations.config import load_manifest
from benka_integrations.delivery import send
from benka_integrations.queue import connection
from models import DigestDocument, DigestItem

SUPERGROUP_ID = int(os.environ["DIGEST_SUPERGROUP_ID"])
TOPIC_ID = int(os.environ["DIGEST_TOPIC_ID"])
FORMAT = "digest-html-v2"


def _pluralize(count: int, one: str, few: str, many: str) -> str:
    mod10 = count % 10
    mod100 = count % 100
    if mod10 == 1 and mod100 != 11:
        return one
    if mod10 in {2, 3, 4} and mod100 not in {12, 13, 14}:
        return few
    return many


def _text(value: str) -> str:
    return " ".join(value.split())


def _urls(item: DigestItem) -> list[str]:
    return list(dict.fromkeys(url for url in [item.post_url, *item.extra_post_urls]
                              if url and urlsplit(url).scheme in {"https", "http"}))


def _story_groups(document):
    # The same selected post can occur in several editorial projections.
    groups = []
    for heading, items in [
        ("Главное", document.must_read),
        *((s.folder, s.items) for s in document.sections),
        ("Коротко", document.new_glance),
    ]:
        for item in items:
            summary = _text(item.summary).casefold()
            urls = _urls(item)
            matches = [g for g in groups if (summary and summary in g["summaries"])
                       or (item.post_url and item.post_url in g["primary_urls"])]
            if matches:
                group = matches[0]
                for other in matches[1:]:
                    group["primary_urls"].update(other["primary_urls"])
                    group["sources"].update(other["sources"])
                    group["summaries"].update(other["summaries"])
                    groups.remove(other)
            else:
                group = dict(heading=heading, item=item, sources={}, summaries=set(), primary_urls=set())
                groups.append(group)
            group["primary_urls"].add(item.post_url)
            group["summaries"].add(summary)
            for url in urls:
                group["sources"].setdefault(url, item.channel)
    return groups


def _story(group):
    item = group["item"]
    by_channel = {}
    for url, channel in group["sources"].items():
        by_channel.setdefault(channel, []).append(f'<a href="{escape(url, quote=True)}">→</a>')
    sources = []
    for channel, arrows in by_channel.items():
        links = arrows[0] if len(arrows) == 1 else "(" + ", ".join(arrows) + ")"
        sources.append(f"<b>{escape(_text(channel) or 'Источник')}</b> {links}")
    text = _text(item.summary)
    lead, separator, detail = text.partition(": ")
    if separator and 3 <= len(lead) <= 68 and not re.search(r"[.!?]", lead):
        summary = f"<b>{escape(lead)}:</b> {escape(detail)}"
    else:
        summary = escape(text)
    marker = "📌" if item.pinned else "🔹"
    source_line = " · ".join(sources) or f"<b>{escape(_text(item.channel) or 'Источник')}</b>"
    return f"{marker} {summary}\n{source_line}"


def _icon(heading):
    return {"главное": tasks_telegram.CUSTOM, "коротко": "⚡", "на полях": "📝",
            "за чем следить": "🔭", "news": "🌐", "work": "💼", "fintech": "💳",
            "startups": "🚀", "investing": "📈"}.get(heading.casefold(), "📁")


def render_digest_html(document: DigestDocument) -> str:
    title, period = _text(document.title), _text(document.period_label)
    if period and period not in title:
        title = f"{title} · {period}"
    stats = document.stats
    count = stats.active_channels_seen or stats.channels_in_scope
    blocks = [f"📰 <b>{escape(title)}</b>\n<i>{count} {_pluralize(count, 'канал', 'канала', 'каналов')}"
              f" · прочитано: {stats.new_posts_seen} · отобрано: {stats.posts_selected}</i>"]
    groups = _story_groups(document)
    headings = {}
    for group in groups:
        headings.setdefault(group["heading"], []).append(_story(group))
    if groups and "Главное" not in headings:
        # Use sourced stories for the lead. Generated lead/theme paraphrases
        # are retained in the archive and do not need a second Telegram slot.
        first = next(iter(headings))
        highlights = headings[first][:2]
        headings[first] = headings[first][2:]
        headings = {"Главное": highlights, **headings}
    folder_links = {s.folder: s.folder_link for s in document.sections if s.folder_link}
    for heading, stories in headings.items():
        if stories:
            label = escape(heading)
            link = folder_links.get(heading)
            if link and urlsplit(link).scheme in {"http", "https"}:
                label = f'<a href="{escape(link, quote=True)}">{label}</a>'
            if heading == "Главное":
                stories = [f"<blockquote>{story}</blockquote>" for story in stories]
            blocks.append(f"{_icon(heading)} <b>{label}</b>\n{stories[0]}")
            blocks.extend(stories[1:])
    seen = {summary for group in groups for summary in group["summaries"]}
    notes = []
    if not groups:
        notes.append(("Главное", document.executive_summary or document.lead or document.themes))
    notes.extend([("На полях", document.low_signal), ("За чем следить", document.watchpoints)])
    for heading, entries in notes:
        lines = []
        for entry in entries:
            value = _text(entry)
            if value and value.casefold() not in seen:
                lines.append("• " + escape(value))
                seen.add(value.casefold())
        if lines:
            body = "\n".join(lines)
            blocks.append(f"{_icon(heading)} <b>{heading}</b>\n<blockquote expandable>{body}</blockquote>")
    return "\n\n".join(blocks)


async def post_digest(document: DigestDocument) -> bool:
    config = load_manifest()
    target = f"telegram:{SUPERGROUP_ID}:{TOPIC_ID}"
    client = connection(config)
    for chunk in _apply_part_headers(_split_text(render_digest_html(document))):
        digest = hashlib.sha256(chunk.encode()).hexdigest()
        identity = f"{os.environ['BENKA_RUN_ID']}:{target}:{digest}"
        await asyncio.to_thread(send, client, config, delivery_id=identity, target=target,
                                text=chunk, transport=partial(tasks_telegram.transmit, format_id=FORMAT), format_id=FORMAT)
    return True
