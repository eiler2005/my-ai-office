"""A private desk for choices, authored observations and drafts in the personal tasks topic."""

from __future__ import annotations

import hashlib
import json
import re
import textwrap
from datetime import timedelta
from urllib.parse import urlsplit

from . import tasks_brief as brief, tasks_sources as sources
from .config import require_active

PREFIX = brief.PREFIX + "desk:"
PICK = r"(?:focus|pitch[12]|reddit[1-3]|last30[1-3])"


def story_key(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]


def feed_items(client, key, excluded_urls):
    """Match the research links visible in this issue; don't select an unavailable source."""
    cached = brief.read(client, key)
    if cached.get("error") or not cached.get("success"):
        return []
    data = cached.get("data", {})
    return [
        {**i, "edition": data.get("edition", ""), "checked": cached["success"]}
        for i in sources.distinct(
            data.get("items", []), excluded_urls, count=3
        )
        if sources.url_key(i.get("url"))
    ]


def research_cards(client, now, pitches):
    """Choose findings against the dated cards of confirmed issues."""
    morning = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = client.zrangebyscore(brief.PREFIX + "sent-days",
                               (morning - timedelta(days=14)).timestamp(),
                               "(" + str(morning.timestamp()))
    seen = {sources.url_key(p.get("url")) for p in pitches}
    editions = set()
    for day in days:
        old = client.get(PREFIX + "edition:" + day)
        if old:
            for key, card in json.loads(old).items():
                if key in {"pitch1", "pitch2", "reddit1", "last301"}:
                    seen.add(sources.url_key(card.get("url")))
                    editions.add((key, card.get("edition")))
    cards = {}
    for feed in ("reddit", "last30"):
        entries = feed_items(client, feed, seen)
        if not entries:
            continue
        stamp = entries[0]["edition"]
        day = stamp[:10]
        earliest = morning.date() if feed == "last30" else (morning - timedelta(days=14)).date()
        if (not earliest.isoformat() <= day <= morning.date().isoformat()
                or (feed + "1", stamp) in editions):
            continue
        for n, item in enumerate(entries, 1):
            cards[feed + str(n)] = item
        seen.add(entries[0]["url"])
    return cards


def save_edition(client, cfg, now, pitches, *, rows=None):
    from .tasks_telegram import inventory

    day = now.date().isoformat()
    key = PREFIX + "edition:" + day
    prior = client.get(key)
    if prior:
        return json.loads(prior)
    cards = {
        "pitch" + str(n): {**v, "edition": v.get("date") or day}
        for n, v in enumerate(pitches[:2], 1)
    }
    cards.update(research_cards(client, now, pitches))
    if rows is None:
        rows = inventory(client, cfg, now)
    verified = [row for row in rows if row[-1]]
    open_items = [
        (task.get("due_on") or "9999", name, task, p)
        for _, name, p, _, _ in verified
        for task in p.get("commitments", [])
        if task["state"] == "open"
    ]
    if verified:
        counts = [
            (name, task)
            for _, name, p, _, _ in verified
            for task in p.get("commitments", [])
        ]
        accepted = sum(t["state"] == "done" for _, t in counts)
        late = sum(
            t["state"] == "open" and bool(t.get("due_on")) and t["due_on"] < day
            for _, t in counts
        )
        stamp = max(row[3] for row in verified)
        why = f"По банку Radar на {stamp:%d.%m в %H:%M} МСК проверено проектов {len(verified)} из {len(rows)}. Принято {accepted}, открыто {len(open_items)}, просрочено {late}."
        cards["hermes"] = {
            "ref_id": "hermes:" + day,
            "title": f"Сводка Hermes за {now:%d.%m.%Y}",
            "edition": day,
            "source": "Личная сводка Hermes",
            "why": why,
        }
    if open_items:
        _, name, task, p = min(open_items, key=lambda row: (row[0], row[1]))
        cards["focus"] = {
            "key": task.get("id", ""),
            "title": name + " · " + task["label"],
            "date": task.get("due_on"),
            "action": p.get("next_action", {}).get("label", ""),
        }
        if task.get("due_on"):
            cards["hermes"]["why"] += (
                " Ближайший срок · "
                + task["due_on"]
                + " — "
                + name
                + ", "
                + task["label"]
                + "."
            )
    client.set(key, brief.dumps(cards), nx=True, ex=90 * 86400)
    return json.loads(client.get(key))


def buttons(cards, day):
    labels = {
        "focus": "Беру на сегодня",
        "pitch1": "✍ Беру тему 1",
        "pitch2": "✍ Беру тему 2",
        "reddit1": "Из Reddit Radar",
        "last301": "Из Last30Days",
    }
    return [
        [(labels[k], f"bd:{day}:{k}") for k in group if k in cards]
        for group in (("focus",), ("pitch1", "pitch2"), ("reddit1", "last301"))
        if any(k in cards for k in group)
    ]


def bind_message(client, day, receipt):
    if receipt.get("status") == "confirmed":
        client.set(PREFIX + "message:" + str(receipt["message_id"]), day, ex=90 * 86400)


def reddit_post(value):
    try:
        url = sources.url_key(value)
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.port is not None:
            return ""
        if parts.hostname in {
            "www.reddit.com",
            "old.reddit.com",
            "reddit.com",
        } and re.fullmatch(
            r"/(?:r/[a-zA-Z0-9_]+/)?comments/[a-zA-Z0-9]+(?:/[a-zA-Z0-9_%-]+){0,2}",
            parts.path,
        ):
            return "https://www.reddit.com" + parts.path
        if parts.hostname == "redd.it" and re.fullmatch(r"/[a-zA-Z0-9]+", parts.path):
            return "https://redd.it" + parts.path
    except ValueError:
        pass
    return ""


def parse(text):
    raw = (text or "").strip()
    if not raw or len(raw) > 3200:
        return None
    raw = re.sub(r"^(?:бенька|беня)[, ]+\s*", "", raw, flags=re.I)
    if m := re.fullmatch(
        r"(мой пример|наблюдение)(?:\s*[:—-]\s*|\n+)(.+)", raw, re.I | re.S
    ):
        return {
            "op": "note",
            "text": m[2].strip(),
            "medium": "hackernoon" if m[1].casefold() == "наблюдение" else "telegram",
        }
    if m := re.fullmatch(
        r"(беру|добавь)\s+(?:источник\s+)?(?:reddit|реддит)\s*:\s*(\S+)\s*\|\s*(.+)",
        raw,
        re.I,
    ):
        url = reddit_post(m[2])
        title = sources.line(m[3], 145)
        if not url or len(title) < 5:
            return {"op": "invalid_link"}
        return {
            "op": "direct" if m[1].casefold() == "беру" else "link",
            "item": {"url": url, "source": "Обсуждение на Reddit", "title": title},
        }
    value = " ".join(raw.casefold().replace("ё", "е").split()).strip(" .!?")
    if m := re.fullmatch(r"мои темы(?: ([1-9]\d?))?", value):
        return {"op": "library", "page": int(m[1] or "1")}
    if m := re.fullmatch(r"(открой|добавь) материал (?:№\s*)?([1-9]\d{0,6})", value):
        return {"op": "reopen" if m[1] == "открой" else "merge", "number": int(m[2])}
    if m := re.fullmatch(
        r"(беру|добавь) сводку hermes(?: за (\d{4}-\d\d-\d\d))?", value
    ):
        return {
            "op": "select" if m[1] == "беру" else "attach",
            "card": "hermes",
            "day": m[2],
        }
    if m := re.fullmatch(r"(hackernoon|черновик) ([1-9]\d?)", value):
        return {
            "op": "page",
            "medium": "hackernoon" if m[1] == "hackernoon" else "telegram",
            "page": int(m[2]),
        }
    if m := re.fullmatch(
        r"(беру|добавь(?: источник)?)\s+(?:тему\s+(\d)|(?:из\s+)?(reddit(?: radar)?|реддит(?: радар)?|last\s*30\s*days)(?:\s+([1-3]))?)(?:\s+за\s+(\d{4}-\d\d-\d\d))?",
        value,
    ):
        tag = (
            "pitch" + m[2]
            if m[2]
            else ("last30" if m[3].startswith("last") else "reddit") + (m[4] or "1")
        )
        return {
            "op": "select" if m[1] == "беру" else "attach",
            "card": tag,
            "day": m[5],
        }
    if value in ("беру на сегодня", "беру задачу", "беру в работу"):
        return {"op": "select", "card": "focus"}
    if value in (
        "мой выбор",
        "мой черновик",
        "черновик для telegram",
        "черновик для телеграма",
        "покажи черновик",
    ):
        return {"op": "show"}
    if value in (
        "в hackernoon",
        "собери hackernoon",
        "подборка для hackernoon",
        "собери разбор для hackernoon",
    ):
        return {"op": "longread"}
    return None


def owner_store(cfg, session):
    return PREFIX + "owner:" + story_key(cfg["target"] + "|" + session("USER_ID"))


def evidence(item):
    return {
        k: item[k]
        for k in (
            "title",
            "url",
            "ref_id",
            "source",
            "edition",
            "date",
            "discussion_url",
            "why",
            "action",
        )
        if item.get(k)
    }


def private_refs(story):
    lines = []
    for ref in story["refs"]:
        label = ref.get("source", "Источник")
        date = (ref.get("edition") or ref.get("date") or "")[:10]
        line = f"{label} · {date} · {ref['title']}".replace(" ·  · ", " · ")
        if ref.get("url"):
            line += "\n" + ref["url"]
        if ref.get("discussion_url") and ref["discussion_url"] != ref.get("url"):
            line += "\nОбсуждение · " + ref["discussion_url"]
        lines.append(line)
    return "\n\n".join(lines)


def telegram_body(story):
    ref = story["refs"][0]
    parts = [story["title"]]
    why = ref.get("why", "").strip()
    if why and why.casefold() != ref["title"].casefold():
        parts.append(why)
    parts.extend(n["text"] for n in story["notes"][-3:])
    if ref.get("action") and not story["notes"]:
        parts.append(ref["action"])
    return "\n\n".join(parts)


def display(story, medium="telegram", page=1):
    draft = story.get(medium) or (telegram_body(story) if medium == "telegram" else "")
    if not draft:
        return "Пока есть материал для разбора. Добавь второй собственный пример командой «Наблюдение: …»."
    urls = list(dict.fromkeys(r["url"] for r in story["refs"] if r.get("url")))
    content = draft + ("\n\nИсточники\n" + "\n".join(urls) if urls else "")
    pages = [""]
    for paragraph in content.split("\n"):
        for line in textwrap.wrap(paragraph, width=1700, break_on_hyphens=False) or [
            ""
        ]:
            combined = (pages[-1] + "\n" + line).lstrip("\n")
            if len(combined.encode("utf-16-le")) // 2 > 3450:
                pages.append(line)
            else:
                pages[-1] = combined
    if page > len(pages):
        return f"В черновике {len(pages)} стр."
    heading = "Черновик для " + ("Telegram" if medium == "telegram" else "HackerNoon")
    more = "HackerNoon" if medium == "hackernoon" else "Черновик"
    suffix = f"\n\nПродолжение · «{more} {page + 1}»." if page < len(pages) else ""
    number = f" · {page}/{len(pages)}" if len(pages) > 1 else ""
    return heading + number + "\n\n" + pages[page - 1] + suffix


def library(state, act):
    # Cards are append-only and serialized in creation order. References keep their
    # original number as the library grows, including cards saved by older versions.
    stories = state["stories"]
    ordered = list(stories.values())
    if act["op"] == "library":
        if not ordered:
            return "Пока нет материалов. Выбери тему под утренней сводкой.", False
        page = act["page"]
        rows = list(reversed(list(enumerate(ordered, 1))))
        shown = rows[(page - 1) * 8 : page * 8]
        if not shown:
            return "На этой странице материалов нет.", False
        lines = ["Мои материалы", ""] + [
            f"{n}. {v['title']} · наблюдений {len(v['notes'])}" for n, v in shown
        ]
        lines += [
            "",
            "«Открой материал N» откроет карточку. «Добавь материал N» возьмёт её наблюдения и ссылки для текущего разбора.",
        ]
        if len(rows) > page * 8:
            lines.append(f"Продолжение · «Мои темы {page + 1}».")
        return "\n".join(lines), False
    number = act["number"]
    if number > len(ordered):
        return "Такой карточки нет. Посмотри «Мои темы».", False
    source = ordered[number - 1]
    active = stories.get(state.get("active"))
    if act["op"] == "reopen":
        state["active"] = source["id"]
        return "Открыта карточка · " + source["title"], active != source
    if not active or active == source:
        return "Открой основную тему и укажи номер другой карточки.", False
    present = {n["text"] for n in active["notes"]}
    new_notes = [
        {**n, "from_story": n.get("from_story", source["id"])}
        for n in source["notes"]
        if n["text"] not in present
    ]
    known = {r.get("ref_id") or r.get("url") for r in active["refs"]}
    refs = [r for r in source["refs"] if (r.get("ref_id") or r.get("url")) not in known]
    if not new_notes and not refs:
        return "Наблюдения и источники этой карточки уже в подборке.", False
    active["notes"].extend(new_notes)
    active["refs"].extend(refs)
    active["revision"] += 1
    active["hackernoon_dirty"] = True
    return (
        f"Добавлено наблюдений · {len(new_notes)}. Источников · {len(refs)}. Можно попросить «Собери HackerNoon».",
        True,
    )


def apply(state, act, cards, day, now):
    op = act["op"]
    stories = state.setdefault("stories", {})
    sid = state.get("active")
    story = stories.get(sid)
    if op in {"library", "reopen", "merge"}:
        return library(state, act)
    if op == "invalid_link":
        return (
            "Пришли ссылку на конкретное обсуждение Reddit и заголовок через знак |.",
            False,
        )
    if op in {"direct", "link"}:
        cards = {"link": act["item"]}
        act = {"card": "link"}
        op = "select" if op == "direct" else "attach"
    if op in ("select", "attach"):
        tag = act["card"]
        if tag not in cards:
            return (
                "В этом выпуске такого пункта нет. Выбери пункт из утренней сводки.",
                False,
            )
        card = cards[tag]
        if tag == "focus":
            focus = state.setdefault("focus", {})
            unchanged = focus.get(day) == card
            focus[day] = card
            return (
                "Уже выбрано на сегодня" if unchanged else "На сегодня выбрано"
            ) + " · " + card["title"] + ". " + card.get("action", ""), not unchanged
        if op == "select":
            key = story_key(card.get("ref_id") or card["url"])
            changed = sid != key
            story = stories.setdefault(
                key,
                {
                    "id": key,
                    "title": card["title"],
                    "refs": [evidence(card)],
                    "notes": [],
                    "revision": 0,
                    "opened": now,
                },
            )
            state["active"] = key
            return (
                ("Выбрана тема" if changed else "Тема уже выбрана")
                + " · "
                + story["title"]
                + ".\nПришли «Мой пример: …». По нему соберу черновик для Telegram.",
                changed,
            )
        if not story:
            return "Сначала выбери основную тему, затем добавь к ней источник.", False
        ref_key = card.get("ref_id") or card["url"]
        if any((r.get("ref_id") or r.get("url")) == ref_key for r in story["refs"]):
            return "Этот источник уже в подборке.", False
        story["refs"].append(evidence(card))
        story["revision"] += 1
        story["hackernoon_dirty"] = True
        return "Добавлен источник к теме «" + story["title"] + "» · " + card[
            "title"
        ], True
    if not story:
        focus = state.get("focus", {}).get(day)
        return (
            "На сегодня · " + focus["title"] + ". " if focus else ""
        ) + "Чтобы начать материал, нажми «Беру тему 1» в сводке.", False
    if op == "show":
        return display(story) if story["notes"] else "Выбрана тема «" + story[
            "title"
        ] + "». Добавь свой пример.", False
    if op == "page":
        return display(story, act["medium"], act["page"]), False
    if op == "note":
        note = act["text"].strip()
        if not 5 <= len(note) <= 2400:
            return "Пришли пример длиной от 5 до 2400 знаков.", False
        if any(n["text"] == note for n in story["notes"]):
            if act.get("medium") == "hackernoon":
                return "Это наблюдение уже в подборке для HackerNoon.", False
            return display(story), False
        story["notes"].append({"text": note, "at": now})
        story["revision"] += 1
        story["hackernoon_dirty"] = True
        if act.get("medium") == "hackernoon":
            return (
                f"Наблюдение сохранено для HackerNoon. Всего в карточке · {len(story['notes'])}.",
                True,
            )
        if not story.get("telegram"):
            story["telegram"] = telegram_body(story)
        return display(story), True
    if op == "longread":
        if story.get("hackernoon") and not story.get("hackernoon_dirty"):
            return display(story, "hackernoon"), False
        if len(story["notes"]) < 2:
            return (
                "Для разбора нужно ещё одно самостоятельное наблюдение. Пришли «Наблюдение: …» или выбери предыдущий материал через «Мои темы».",
                False,
            )
        notes = "\n\n".join(
            f"{i}. {n['text']}" for i, n in enumerate(story["notes"], 1)
        )
        return ("Материалы для HackerNoon · " + story["title"] + "\n\n" + notes)[
            :1850
        ] + "\n\n" + private_refs(story)[
            :950
        ] + "\n\nМожно попросить «напиши английский черновик для HackerNoon».", False
    raise ValueError("Unknown editorial operation")


def operate(config, session, act, *, expected_message=None):
    cfg = brief.authorize_topic(config, session)
    require_active(config, "tasks_editorial")
    from .queue import connection

    client = connection(config)
    now = brief.clock()
    if expected_message:
        bound = client.get(PREFIX + "message:" + str(expected_message))
        if not bound or bound != act.get("day"):
            raise PermissionError(
                "This button is not attached to its confirmed tasks issue"
            )
    day = act.get("day") or now.date().isoformat()
    cards = json.loads(client.get(PREFIX + "edition:" + day) or "{}")
    key = owner_store(cfg, session)
    event = story_key(session("MESSAGE_ID"))

    def change(pipe):
        state = json.loads(pipe.get(key) or "{}")
        seen = state.setdefault("seen", {})
        if event in seen:
            return seen[event], False
        reply, changed = apply(
            state, act, cards, now.date().isoformat(), now.isoformat()
        )
        if changed:
            seen[event] = reply
            while len(seen) > 32:
                seen.pop(next(iter(seen)))
            pipe.multi()
            pipe.set(key, brief.dumps(state))
        return reply, changed

    return client.transaction(change, key, value_from_callable=True)


def author_tool(config, session, args):
    """The native Hermes turn can polish a selected draft and save against the revision it read."""
    from .queue import connection

    cfg = brief.authorize_topic(config, session)
    require_active(config, "tasks_editorial")
    db = connection(config)
    key = owner_store(cfg, session)

    def operation(pipe):
        state = json.loads(pipe.get(key) or "{}")
        sid = state.get("active")
        story = state.get("stories", {}).get(sid)
        if not story:
            return {"error": "Выбери тему в утренней сводке."}
        if args["job"] == "tasks-author-context":
            return {
                "id": sid,
                "revision": story["revision"],
                "title": story["title"],
                "evidence": story["refs"],
                "observations": story["notes"],
                "draft": story.get("telegram", ""),
                "hackernoon_draft": story.get("hackernoon", ""),
                "private": True,
            }
        medium = args.get("medium")
        if (
            medium not in ("telegram", "hackernoon")
            or args.get("story") != sid
            or args.get("revision") != story["revision"]
        ):
            return {"error": "Подборка изменилась. Перечитай редакционную карточку."}
        if len(story["notes"]) < (2 if medium == "hackernoon" else 1):
            return {"error": "Сначала нужны собственные наблюдения автора."}
        body = (args.get("body") or "").strip()
        # Citations are appended from the selected references, separate from the model's prose.
        if not 80 <= len(body) <= 8500 or re.search(r"https?://|t\.me/", body, re.I):
            return {
                "error": "Нужен текст без ссылок, от 80 до 8500 знаков. Источники добавятся из карточки."
            }
        story[medium] = body
        if medium == "hackernoon":
            story["hackernoon_dirty"] = False
        story["revision"] += 1
        pipe.multi()
        pipe.set(key, brief.dumps(state))
        return {
            "saved": True,
            "medium": medium,
            "id": sid,
            "revision": story["revision"],
            "text": body,
            "sources": story["refs"],
        }

    return db.transaction(operation, key, value_from_callable=True)
