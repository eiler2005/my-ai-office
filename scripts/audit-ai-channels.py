#!/usr/bin/env python3
"""Review a private JSON export of authorized Telegram API channel samples.

Offline only. The script never connects to Telegram or modifies the worker.
"""
import argparse
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


TERMS = {
    "ИИ": r"(?<![\w/])(?:ai|ии|genai|gen[ -]?ai)(?!\w)|нейросет\w*|нейронн\w* сет\w*|искусственн\w+ интеллект\w*|artificial intelligence",
    "LLM": r"\bllms?\b|\bslms?\b|\brag\b|language model|языков\w+ модел|больш\w+ модел|генератив\w+|\bmultimodal\b",
    "ML": r"\bml\b|\bмашинн\w+ обучен\w+|machine learning|computer vision|компьютерн\w+ зрени\w+|\bmachine intelligence\b|\btransformer\b|\bpytorch\b|\bTensorFlow\b|\bMLOps\b|\bdeep learning\b",
    "агенты": r"ai[ -]?agent|ии[ -]?агент|\bагентн\w+\b|\bmcp\b.{0,30}(?:server|сервер|client|клиент)|мультиагент\w*|\bvibe[ -]?cod\w*|\bвайб[ -]?код\w*|\bконтекстн\w+ окн\w+|агент\w* (?:для кода|кодировани\w+|разработки)|\bпромпт\w*",
    "модели / инструменты": r"\bchatgpt\b|\bgpt[ -]?\d|\bopenai\b|\bclaude\b|\banthropic\b|\bgemini\b|\bdeepseek\b|\bqwen\b|\bcodex\b|\bgrok\b|\bllama\b|\bmistral\b|\bopenclaw\b|\bperplexity\b|\bnotebooklm\b|\bmidjourney\b|\bstable diffusion\b|\bcomfyui\b|\bgigachat\b|\bшедеврум\b|\byandexgpt\b|\baliceai\b|\bsora[ -]?\d|\bkling\b|\bhugging[ -]face\b|\bminimax\b|\bnano banana\b|\bdeepmind\b|\bharness\b.{0,25}agent",
    "генерация медиа": r"генерац\w+ (?:видео|изображени\w+|картин\w+|музык\w+|текст\w+)|генерировать (?:видео|изображени\w+)|image generation|text[ -]to[ -](?:image|video|text|speech)",
}
AI = {name: re.compile(exp, re.I) for name, exp in TERMS.items()}
RU = re.compile(r"\bросси\w*|\bроссийск\w*|\bрф\b|\bмоскв\w*|\brussia\w*|\bsber\w*|\bсбер\w*|\bягпт\b|\bяндекс\w*|\byandex\w*|\bальфа[ -]банк\b|\b(?:тинькофф|т-банк|мтс|ростелеком|вконтакте|хабр)\b|\bминцифры\b|\bgigachat\b|\bшедеврум\b|\bиннополис\b|\bсадовое кольцо\b", re.I)
WORLD = re.compile(r"\b(?:openai|anthropic|claude|chatgpt|gemini|deepseek|qwen|grok|xai|openclaw|llama|nvidia|deepmind|microsoft|mistral|google|amazon|meta|stanford|berkeley|hugging[ -]?face|midjourney|minimax|alibaba|baidu|openrouter|y combinator)\b|\bсша\b|\bкитай\w*|\bевросоюз\w*|\bамериканск\w+|\bмеждународн\w+|\bкремниев\w+ долин\w*|\bworldwide\b|\bglobal\b", re.I)
FOCUSES = {
    "dedicated": "ИИ — профильный",
    "mixed": "ИИ — смешанный",
    "no-evidence": "ИИ-фокус не найден",
    "insufficient": "Недостаточно данных",
}
GEOS = {"ru": "Россия", "international": "Международные", "both": "Россия и мир",
        "uncertain": "Неопределённый фокус"}
SCOPES = {"approved": "В дайджесте", "out-of-scope": "Вне дайджеста",
          "excluded": "Исключён / без чтения", "catalog-only": "Только в конфигурации"}
SAFE_USERNAME = re.compile(r"[A-Za-z0-9_]{5,32}")
MSK = timezone(timedelta(hours=3))


def compact(s):
    return " ".join(str(s or "").split())


def clean(s):
    return (compact(s).replace("\\", "\\\\").replace("|", "｜").replace("<", "‹").replace(">", "›")
            .replace("[", "［").replace("]", "］").replace("**", "＊"))


def matches(text):
    return [label for label, regex in AI.items() if regex.search(text)]


def msk_day(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(MSK)
    return timestamp.date().isoformat()


def channel_id(value):
    value = int(value)
    if value > 0:
        return -10**12 - value
    return value


def load_export(api, catalog):
    folders = catalog["folders"]
    approved_items = [item for f in folders for item in f["channels"] if item["status"] == "in-scope"]
    approved = {channel_id(item["id"]): item for item in approved_items}
    out = []
    seen = set()
    for channel in api:
        cid = channel_id(channel["id"])
        if cid in seen:
            raise ValueError("Duplicate Telegram channel IDs in export")
        seen.add(cid)
        status = channel["status"]
        scope = "excluded" if status == "excluded" else "approved" if cid in approved else "out-of-scope"
        posts = []
        if status == "read":
            for post in channel.get("posts", []):
                key = post.get("id") or post["path"].rstrip("/").rsplit("/", 1)[-1]
                posts.append({**post, "id": int(key)})
        out.append({**channel, "id": cid, "posts": posts, "scope": scope,
                    "error": None if status == "read" else status, "api_status": status})
    for cid in set(approved) - seen:
        out.append({**approved[cid], "id": cid, "scope": "catalog-only", "api_status": "catalog-only",
                    "error": "catalog-only", "posts": []})
    placement_status = Counter(item["status"] for f in folders for item in f["channels"])
    stats = {
        "actual_channels": len(api),
        "scope_duplicates": len(approved_items) - len(approved),
        "scope_records": len(approved_items),
        "scope_unique": len(approved),
        "nonbroadcast_records": placement_status["non-broadcast"],
        "unapproved_records": placement_status["not-approved"],
        "excluded_records": placement_status["excluded"] + placement_status["excluded-channel"],
        "api_read": sum(r["api_status"] == "read" for r in out),
        "pending": sum(r["api_status"] == "pending" for r in out),
    }
    return out, stats


def classify(row, as_of):
    cutoff = (as_of - timedelta(days=30)).isoformat()
    until = as_of.isoformat()
    unique = {}
    repeated = Counter(
        line.casefold()
        for post in row.get("posts", [])
        for line in {compact(x).casefold() for x in post["text"].splitlines() if 8 <= len(compact(x)) < 240}
    )
    boilerplate = {line for line, count in repeated.items() if count >= 3}
    for post in row.get("posts", []):
        body = compact(" ".join(line for line in post["text"].splitlines()
                                if compact(line).casefold() not in boilerplate))
        day = msk_day(post["date"])
        if len(body) >= 20 and day <= until:
            unique.setdefault(post.get("grouped_id") or post["id"], {**post, "text": body, "day": day})
    texts = sorted(unique.values(), key=lambda p: p["date"], reverse=True)
    sample = [{**post, "markers": matches(post["text"])}
              for post in texts if post["day"] >= cutoff]
    signal = [p for p in sample if p["markers"]]
    desc = compact(row.get("description"))
    descriptor_terms = matches(row["name"] + " " + desc)
    n, m = len(sample), len(signal)
    status = "insufficient"
    if n >= 3 and m >= 3 and ((m / n >= .6 and descriptor_terms) or m / n >= .75):
        status = "dedicated"
    elif n >= 4 and m >= (3 if n >= 10 else 2) and m / n >= .15:
        status = "mixed"
    elif n >= 5:
        status = "no-evidence"

    ru = [p for p in signal if RU.search(p["text"])]
    world = [p for p in signal if WORLD.search(p["text"])]
    geo = "uncertain"
    if m >= 2:
        if len(ru) >= 2 and len(world) >= 2 and min(len(ru), len(world)) / m >= .20:
            geo = "both"
        elif len(ru) >= 2 and len(ru) / m >= .50:
            geo = "ru"
        elif len(world) >= 2 and len(world) / m >= .50 and len(ru) / m < .20:
            geo = "international"
    return {**row, "n": n, "m": m, "recent": sample,
            "older": [p for p in texts if p["day"] < cutoff], "description_terms": descriptor_terms,
            "status": status, "geo": geo, "signal": signal, "ru": ru, "world": world}


def post_link(channel, post, *, full_date=False):
    day = post.get("day") or msk_day(post["date"])
    month_day = f"{day[8:10]}.{day[5:7]}"
    if full_date:
        month_day += f".{day[:4]}"
    path = (post.get("path") or "").removeprefix("https://t.me/").strip("/")
    if re.fullmatch(r"(?:[A-Za-z0-9_]{5,32}|c/\d+)/\d+", path):
        return f"[→ {month_day}](https://t.me/{path})"
    username = channel.get("username") or ""
    cid = int(channel["id"])
    if SAFE_USERNAME.fullmatch(username):
        prefix = username
    elif cid < -10**12:
        prefix = f"c/{-10**12 - cid}"
    else:
        prefix = f"c/{abs(cid)}"
    return f'[→ {month_day}](https://t.me/{prefix}/{int(post["id"])})'


def evidence(row):
    if row.get("error"):
        if row.get("scope") == "excluded":
            return "Исключение настроено. История не запрашивалась"
        if row.get("scope") == "catalog-only":
            return "В конфигурации есть, в текущем API-списке подписок не найден"
        if row.get("error") == "pending":
            return "Выборка ещё не получена"
        return "Telegram API не вернул историю"
    n, m = row["n"], row["m"]
    parts = [f"{m}/{n} ИИ-маркеров"]
    if row["signal"]:
        markers = Counter(x for p in row["signal"] for x in p["markers"])
        parts.append(", ".join(x for x, _ in markers.most_common(3)))
        # Pick cross-geography examples if available, then a different topical example.
        posts = list({p["id"]: p for p in row["ru"][:1] + row["world"][:1] + row["signal"][:3]}.values())[:3]
        parts.append(" ".join(post_link(row, p) for p in posts))
        if row["status"] in ("dedicated", "mixed"):
            chosen = row["ru"] + row["world"]
            hints = Counter(
                v.group()
                for post in {p["id"]: p for p in chosen}.values()
                for exp in [RU, WORLD] for v in exp.finditer(post["text"])
            )
            if hints:
                parts.append("ориентиры " + clean(", ".join(x for x, _ in hints.most_common(4))))
    elif row["recent"]:
        parts.append(" ".join(post_link(row, p) for p in row["recent"][:1]))
    if row["older"] and n < 5:
        parts.append("старше 30 дней " + post_link(row, row["older"][0]))
    if row["description_terms"] and row["status"] == "insufficient":
        parts.append("ИИ в названии/описании")
    if row.get("note"):
        parts.append(clean(row["note"]))
    return " · ".join(parts)


def historical(row):
    """Keep archival AI evidence separate from present editorial classifications."""
    if row["status"] != "insufficient" or row.get("error"):
        return None
    old = row["older"]
    hits = [p for p in old if matches(p["text"])]
    dates = sorted({p["day"] for p in hits})
    if len(hits) < 4 or len(dates) < 3 or len(hits) / len(old) < .40:
        return None
    if date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0]) < timedelta(days=7):
        return None
    status = "dedicated" if len(hits) / len(old) >= .65 else "mixed"
    ru = [p for p in hits if RU.search(p["text"])]
    world = [p for p in hits if WORLD.search(p["text"])]
    if len(ru) >= 2 and len(world) >= 2 and min(len(ru), len(world)) / len(hits) >= .20:
        geo = "both"
    elif len(ru) >= 2 and len(ru) / len(hits) >= .50:
        geo = "ru"
    elif len(world) >= 2 and len(world) / len(hits) >= .50 and len(ru) / len(hits) < .20:
        geo = "international"
    else:
        geo = "uncertain"
    status = row.get("history_status", status)
    if status == "unconfirmed":
        return None
    geo = row.get("history_geo", geo)
    if status not in ("dedicated", "mixed") or geo not in GEOS:
        raise ValueError("Unexpected archival assessment")
    return {**row, "history_status": status, "history_geo": geo, "history_dates": dates,
            "history_posts": hits, "history_ru": ru, "history_world": world}


def append_history(lines, rows):
    history = [h for r in rows if (h := historical(r))]
    counts = Counter((r["history_geo"], r["history_status"]) for r in history)
    lines.extend(["## ИИ в старых публикациях", "",
                  f"У **{len(history)}** каналов из группы «Недостаточно данных» в старой выборке "
                  "подтверждается ИИ-тематика. Это список для наблюдения. Он не меняет недавние оценки, "
                  "итоговое число каналов или набор источников выпуска.", "",
                  "Учитывались минимум четыре старых поста об ИИ за три разные даты с размахом от "
                  "семи дней и долей от 40% старой выборки. От 65% — профильная тематика. "
                  "География относится к просмотренным публикациям, не к языку канала.", "",
                  "| Редакционный фокус | Профильных | Смешанных |", "| --- | ---: | ---: |"])
    lines.extend(f"| {label} | {counts[key, 'dedicated']} | {counts[key, 'mixed']} |"
                 for key, label in GEOS.items())
    if history:
        lines.extend(["", "| Канал | Тема в старых постах | География | Основание |",
                      "| --- | --- | --- | --- |"])
        for r in sorted(history, key=lambda x: (list(GEOS).index(x["history_geo"]),
                                                x["history_status"], x["name"].casefold())):
            posts = r["history_posts"]
            markers = Counter(x for p in posts for x in matches(p["text"]))
            terms = ", ".join(x for x, _ in markers.most_common(3))
            chosen = list({p["id"]: p for p in posts[:1] + r["history_ru"][:1] +
                           r["history_world"][:1] + posts[-1:]}.values())
            links = " ".join(post_link(r, p, full_date=True) for p in chosen)
            name = clean(r["name"])
            handle = r.get("username") or ""
            if SAFE_USERNAME.fullmatch(handle):
                name += f" (@{handle})"
            note = f' · {clean(r["history_note"])}' if r.get("history_note") else ""
            lines.append(f"| {name} | {FOCUSES[r['history_status']]} | {GEOS[r['history_geo']]} | "
                         f"{len(posts)}/{len(r['older'])} постов · {terms} · {links}{note} |")
    lines.append("")


def report(rows, data, as_of):
    cutoff = as_of - timedelta(days=30)
    counts = Counter(r["status"] for r in rows)
    scopes = Counter(r.get("scope") for r in rows)
    ai = [r for r in rows if r["status"] in ("dedicated", "mixed")]
    cross = Counter((r["geo"], r["status"]) for r in ai)
    recent_channels = sum(bool(r["n"]) for r in rows)
    archive_channels = sum(bool(r["older"]) for r in rows)
    title = f"# Telegram-каналы об ИИ · {as_of:%d.%m.%Y}"
    lines = [title, "", f"В текущих подписках **{data['actual_channels']} уникальных каналов**. "
             f"Всего строк в реестре — **{len(rows)}**, включая {scopes['catalog-only']} исторических записей из конфигурации. "
             f"Профильных об ИИ — **{counts['dedicated']}**, смешанных — **{counts['mixed']}**. "
             f"ИИ-фокус не найден у **{counts['no-evidence']}**. Недостаточно данных по **{counts['insufficient']}**.",
             "", "| Редакционный фокус | Профильных | Смешанных |", "| --- | ---: | ---: |"]
    lines.extend(f"| {label} | {cross[key, 'dedicated']} | {cross[key, 'mixed']} |"
                 for key, label in GEOS.items())
    lines.extend(["", "## С чего начать", ""])
    for geo, label in GEOS.items():
        top = sorted((r for r in ai if r["geo"] == geo and r["status"] == "dedicated"),
                     key=lambda r: (-(r.get("pick", False)), -r["m"], -r["m"] / max(1, r["n"]), r["name"]))[:7]
        if top:
            lines.append(f"- **{label}** — " + ", ".join(
                f'[{clean(r["name"])}](https://t.me/{r["username"]})'
                if SAFE_USERNAME.fullmatch(r.get("username") or "") else clean(r["name"])
                for r in top))
    lines.extend(["", "## Охват и метод", "",
                  f"- Источник — список подписок и тексты через Telegram API в Hermes, включая архивные подписки. "
                  f"В текущем дайджесте **{scopes['approved']}** подписок, вне него **{scopes['out-of-scope']}**, "
                  f"исключённых из чтения **{scopes['excluded']}**.",
                  f"- В конфигурации обычного дайджеста **{data['scope_records']}** разрешённых записей в папках, "
                  f"или **{data['scope_unique']}** уникальных ID. Повторных вхождений **{data['scope_duplicates']}**. "
                  f"Дополнительно отсеяно **{data['nonbroadcast_records']}** записей групп и других неканальных сущностей, "
                  f"**{data['unapproved_records']}** записей неразрешённых папок и **{data['excluded_records']}** "
                  "явно исключённых записей.",
                  f"- Telegram API вернул историю для **{data['api_read']}** каналов. "
                  f"С {cutoff:%d.%m.%Y} по {as_of:%d.%m.%Y} выборка дала **{sum(r['n'] for r in rows)}** "
                  f"читаемых постов из **{recent_channels}** каналов. В **{archive_channels}** каналах API "
                  "также вернул публикации за пределами окна. Они не входят в долю свежих упоминаний.",
                  "- Для каждой подписки сверены свежие текстовые посты. Первичный разбор сопоставляет маркеры тем "
                  "и долю упоминаний, редакционные поправки уточняют спорные названия, широкие редакции и контекст. "
                  "Маркеры не заменяют редакционную оценку каждого поста. Профильный канал систематически пишет об ИИ. "
                  "Смешанный канал делает это наряду с другими темами. "
                  "«ИИ-фокус не найден» означает, что по имеющейся выборке систематической темы не видно. "
                  "Маленькая или недоступная выборка отдельно помечена как недостаточная.",
                  "- «Россия» означает фокус на российском рынке, продуктах, компаниях или регулировании. "
                  "«Международные» означает фокус на мировых продуктах, исследованиях или зарубежных рынках. "
                  "Язык канала не определяет географию. При наличии обеих линий — «Россия и мир», "
                  "а при нехватке сигналов — «Неопределённый фокус».",
                  "- Ссылки открывают примеры использованных постов. Часть приватных ссылок доступна только подписчику. "
                  "Telegram API отдавал до 20 последних сообщений на канал. Медиа без читаемого текста и повторяющиеся "
                  "подписи из расчёта исключены.", ""])
    if data["pending"]:
        lines.extend([f"> Аудит ещё не окончен. История ожидается по {data['pending']} каналам.", ""])
    for geo, name in GEOS.items():
        group = [r for r in ai if r["geo"] == geo]
        lines.extend([f"## {name} ({len(group)})", ""])
        append_rows(lines, group, include_focus=True)
    append_history(lines, rows)
    for focus in ("no-evidence", "insufficient"):
        group = [r for r in rows if r["status"] == focus]
        lines.extend([f"## {FOCUSES[focus]} ({len(group)})", ""])
        append_rows(lines, group, include_focus=False)
    return "\n".join(lines)


def append_rows(lines, rows, include_focus):
    if not rows:
        lines.extend(["Нет подтверждённых каналов в этой группе.", ""])
        return
    focus_col = " Статус |" if include_focus else ""
    sep = " --- |" if include_focus else ""
    lines.extend([f"| Канал |{focus_col} Контур | Основание |", f"| --- |{sep} --- | --- |"])
    for r in sorted(rows, key=lambda x: (x["status"], x["name"].casefold(), int(x["id"]))):
        handle = r.get("username") or ""
        name = f'{clean(r["name"])} (@{handle})' if SAFE_USERNAME.fullmatch(handle) else clean(r["name"])
        focus = f' {FOCUSES[r["status"]]} |' if include_focus else ""
        scope = SCOPES.get(r.get("scope"), "Не определён")
        lines.append(f"| {name} |{focus} {scope} | {evidence(r)} |")
    lines.append("")


def print_candidates(rows, mode):
    for r in sorted(rows, key=lambda v: (-v["m"], v["name"].casefold())):
        candidate = r["m"] > 0 or r["description_terms"]
        if candidate != (mode == "candidates"):
            continue
        print(f'{r["id"]} | {r["name"]} | {r.get("username") or ""} | {r["status"]} {r["geo"]} | {r["m"]}/{r["n"]} | {r["scope"]} | {r.get("description") or ""}')
        for p in (r["signal"] + [p for p in r["recent"] if not p["markers"]][:2])[:8]:
            print(f'  {p["id"]} {p["text"][:150]}')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--catalog", type=Path, required=True)
    p.add_argument("--as-of", type=date.fromisoformat, required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--inspect", choices=("candidates", "other"))
    p.add_argument("--annotations", type=Path)
    p.add_argument("--supplements", type=Path)
    args = p.parse_args()
    if not args.output and not args.inspect and not args.supplements:
        p.error("specify --output, --inspect or --supplements")
    items, stats = load_export(json.loads(args.input.read_text()), json.loads(args.catalog.read_text()))
    rows = [classify(row, args.as_of) for row in items]
    if args.annotations:
        annotations = json.loads(args.annotations.read_text())
        known_ids = {str(r["id"]) for r in rows}
        if set(annotations) - known_ids:
            raise ValueError("Unknown channel IDs in editorial amendments")
        for row in rows:
            amendments = annotations.get(str(row["id"]), {})
            if set(amendments) - {"status", "geo", "note", "pick", "supplement", "history_status",
                                   "history_geo", "history_note"}:
                raise ValueError("Unexpected editorial amendment")
            row.update(amendments)
            if row["status"] not in FOCUSES or row["geo"] not in GEOS:
                raise ValueError("Unexpected status or geography")
    if args.inspect:
        print_candidates(rows, args.inspect)
    if args.output:
        fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(report(rows, stats, args.as_of))
        total = Counter((r["status"], r["geo"]) for r in rows)
        print(f"Reviewed {len(rows)} rows: {dict(total)}")
    if args.supplements:
        if stats["pending"]:
            raise ValueError("Not writing supplements from an incomplete export")
        supplements = []
        for r in rows:
            if r["scope"] != "out-of-scope" or r["api_status"] != "read":
                continue
            enough = r["n"] >= 5 and r["m"] >= 4
            if enough and (r.get("supplement", False) or
                           r["status"] == "dedicated" and r["m"] / r["n"] >= .65 and
                           r.get("supplement") is not False):
                supplements.append({"id": r["id"], "name": r["name"], "username": r.get("username") or "",
                                    "broadcast": True})
        fd = os.open(args.supplements, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(supplements, file, ensure_ascii=False, indent=2)
        print(f"AI-only supplements: {len(supplements)}")


if __name__ == "__main__":
    main()
