"""
Render and post structured digests to Telegram.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
from functools import partial
from html import escape, unescape
from urllib.parse import urlsplit

from benka_integrations import tasks_telegram
from benka_integrations.config import load_manifest
from benka_integrations.delivery import send
from benka_integrations.queue import connection
from models import DigestDocument, DigestItem

SUPERGROUP_ID = int(os.environ["DIGEST_SUPERGROUP_ID"])
TOPIC_ID = int(os.environ["DIGEST_TOPIC_ID"])
MAX_MSG_LEN = 3900
FORMAT = "digest-html-v1"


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
        sources.append(f"{escape(_text(channel) or 'Источник')} {links}")
    summary = ("📌 " if item.pinned else "") + escape(_text(item.summary))
    return summary + "\n" + (" · ".join(sources) or escape(item.channel))


def _icon(heading):
    return {"Главное": tasks_telegram.CUSTOM, "Коротко": "⚡", "На полях": "📝",
            "За чем следить": "🔭"}.get(heading, "📁")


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


def _units(markup):
    plain = unescape(re.sub(r"<[^>]*>", "", markup))
    return len(plain.encode("utf-16-le")) // 2


def _split_text(text):
    chunks = []
    current = ""
    for block in text.split("\n\n"):
        if _units(block) > MAX_MSG_LEN:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_split_long_block(block))
            continue
        combined = current + "\n\n" + block if current else block
        if _units(combined) > MAX_MSG_LEN:
            chunks.append(current)
            current = block
        else:
            current = combined
    if current:
        chunks.append(current)
    return chunks


def _split_long_block(block):
    # Tokenize only our own escaped markup; close and reopen active entities.
    opened, chunks, parts = [], [], []
    size = 0
    for token in re.findall(r"<[^>]+>|&[^;\s]+;|.", block, re.S):
        if token.startswith("<"):
            if token.startswith("</"):
                opened.pop()
            else:
                tag = token[1:-1].split()[0]
                opened.append((token, f"</{tag}>"))
        else:
            width = len(unescape(token).encode("utf-16-le")) // 2
            if size + width > MAX_MSG_LEN:
                chunks.append("".join(parts + [end for _, end in reversed(opened)]))
                parts = [start for start, _ in opened]
                size = 0
            size += width
        parts.append(token)
    if size:
        chunks.append("".join(parts))
    return chunks


def _apply_part_headers(chunks):
    if len(chunks) < 2:
        return chunks
    return [f"{chunk}\n\n<i>{idx}/{len(chunks)}</i>" for idx, chunk in enumerate(chunks, 1)]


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
