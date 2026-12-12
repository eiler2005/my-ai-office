"""Read the small, operator-selected inputs for the private tasks brief."""
from __future__ import annotations

import json
import re
import ssl
import unicodedata
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

MAX_BYTES = 5_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_json(url, *, data=None, token=None, context=None, timeout=15):
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, headers=headers, data=json.dumps(data).encode() if data is not None else None)
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Source response exceeds the limit")
    return json.loads(raw)


def radar(settings, keys):
    endpoint = urlsplit(settings["radar_url"])
    if endpoint.scheme != "https" or endpoint.username or endpoint.password or endpoint.path != "/v1/poll":
        raise ValueError("Expected the configured private HTTPS poll endpoint")
    data = read_json(settings["radar_url"], data={"projects": keys},
                     token=Path(settings["radar_token_file"]).read_text().strip(),
                     context=ssl.create_default_context(cafile=settings["radar_ca_file"]), timeout=40)
    rows = data.get("projects", [])
    if (data.get("schema_version") != 1 or data.get("requested_projects") != keys
            or sorted(row["key"] for row in rows) != sorted(keys)):
        raise ValueError("Incomplete or unexpected Radar scope")
    for row in rows:
        bank = next(a for a in row["authorities"] if a["key"] == "bank")
        if bank["result"] == "ok":
            observed = datetime.fromisoformat(bank["last_success_at"])
            if observed.tzinfo is None or not isinstance(row["commitments"], list):
                raise ValueError("Invalid bank observation")
    return rows


def line(text, limit):
    return " ".join(str(text or "").split())[:limit].strip()


def url_key(value):
    p = urlsplit(str(value or "").strip())
    if p.scheme not in {"https", "http"} or not p.hostname or p.username or p.password or len(p.geturl()) > 750:
        return ""
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.startswith("utm_") and k not in {"ref_src", "fbclid"}]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), urlencode(query), ""))


def candidate(title, url, *, source, when="", why="", action=""):
    url, title = url_key(url), line(title, 145)
    if not url or not title:
        return None
    date = ""
    if when:
        try:
            date = datetime.fromisoformat(str(when)).date().isoformat()
        except ValueError:
            try:
                date = parsedate_to_datetime(str(when)).date().isoformat()
            except (TypeError, ValueError, OverflowError):
                pass
    return {"title": title, "url": url, "source": source, "date": date,
            "why": line(why, 320), "action": line(action, 180)}


def last30(settings):
    files = sorted(Path(settings["last30_dir"]).glob("????-??-??/*.json"), reverse=True)
    for path in files:
        if path.stat().st_size > MAX_BYTES:
            continue
        d = json.loads(path.read_text())
        if d.get("preset_id") != settings["last30_preset"]:
            continue
        items = [candidate(t.get("title"), t.get("url"), source="Last30Days", why=t.get("snippet"))
                 for t in (d.get("global_themes") or d.get("themes") or [])[:15]]
        return {"edition": d["generated_at"], "items": [i for i in items if i],
                "coverage": f'{d.get("successful_queries", 0)}/{d.get("total_queries", 0)}'}
    raise FileNotFoundError("No matching digest")


def reddit(settings):
    base = settings["reddit_url"].rstrip("/")
    page = read_json(base + "/api/v2/engine/stories?channel=broad&page_size=10&sort=fresh")
    edition = page["publication_id"]
    if not edition or page.get("preview"):
        raise ValueError("No published edition")
    items = []
    for row in page["items"]:
        for evidence in row.get("evidence_items", []):
            url = evidence.get("target_url") or evidence.get("canonical_url") or evidence.get("discussion_url")
            item = candidate(row["title"], url, source="Reddit Radar", when=evidence.get("published_at"),
                             why=row.get("summary_ru"))
            if item:
                discussion = url_key(evidence.get("discussion_url"))
                domain = urlsplit(discussion).hostname or ""
                if domain in {"reddit.com", "redd.it"} or domain.endswith(".reddit.com"):
                    item["discussion_url"] = discussion
                items.append(item)
                break
    history = read_json(base + "/api/v2/engine/publications?channel=broad")
    versions = history if isinstance(history, list) else history.get("items", history.get("publications", []))
    version = next((v for v in versions if v.get("publication_id") == edition), {})
    return {"id": edition, "edition": version.get("published_at") or version.get("created_at") or "",
            "items": items}


def reddit_thread(value):
    try:
        parts = urlsplit(url_key(value))
        if parts.scheme != "https" or parts.port is not None:
            return ""
    except ValueError:
        return ""
    if parts.hostname in {"www.reddit.com", "old.reddit.com", "reddit.com"}:
        match = re.fullmatch(r"/(?:r/[^/]+/)?comments/([a-z0-9]+)(?:/[^/]+)?", parts.path, re.I)
    elif parts.hostname == "redd.it":
        match = re.fullmatch(r"/([a-z0-9]+)", parts.path, re.I)
    else:
        return ""
    return "https://www.reddit.com/comments/" + match[1].lower() if match else ""


DISCUSSION_ANGLES = (
    (r"\b(compact\w*|context window|handoff|memory|forget\w*)\b",
     "Возьми одну длинную задачу и проверь, какие решения и следующий шаг сохранились в новой сессии."),
    (r"\b(review\w*|verif\w*|eval\w*|benchmarks?)\b",
     "Возьми одну задачу и сравни, какие пропуски нашлись при самопроверке и при отдельной проверке по критериям."),
    (r"\b(local model|local llm|open weights|self.host\w*)\b",
     "Сравни две модели на одной регулярной задаче и покажи, какую оставил после недели работы и почему."),
    (r"\b(workflow\w*|automat\w*|manual\w*|time saving\w*)\b",
     "Разбери одну повторяющуюся задачу и замерь отдельно исполнение, проверку результата и ручные исправления."),
    (r"\b(saas|prototype|paying customer\w*|product idea\w*)\b",
     "На одном своём проекте сопоставь время на прототип с тем, когда появился первый проверяемый сигнал спроса."),
)


def reddit_discussion(row, source):
    url = reddit_thread(row.get("discussion_url"))
    if not url:
        return None
    title = row.get("title") or ""
    excerpt = row.get("summary_ru") or row.get("excerpt") or ""
    community = line(row.get("subreddit") or row.get("source_section"), 45)
    angle = next((action for pattern, action in DISCUSSION_ANGLES
                  if re.search(pattern, title + " " + line(excerpt, 320), re.I)), "")
    item = candidate(title, url, source=source, when=row.get("published_at"),
                     why=f"Обсуждение в r/{community} · {excerpt}" if community else excerpt,
                     action=angle)
    return {**item, "discussion": True} if item and item["date"] else None


def reddit_discussion_feed(rows, source, release):
    items = [item for row in rows if (item := reddit_discussion(row, source))]
    return {"id": release, "edition": max((item["date"] for item in items), default=""),
            "items": distinct(items, count=100)}


def reddit_pulse(settings):
    base = settings["reddit_url"].rstrip("/") + "/api/v2/reddit-pulse"
    latest = read_json(base + "/summary", timeout=5)
    release = latest["signal_release_id"]
    if not release:
        return reddit_discussion_feed([], "Reddit Pulse", "")
    page = read_json(base + "?" + urlencode({"signal_release": release, "page_size": 150,
                                            "sort": "comments"}), timeout=5)
    if page["signal_release_id"] != release:
        raise ValueError("Reddit Pulse release changed")
    return reddit_discussion_feed(page["items"], "Reddit Pulse", release)


def reddit_selection(settings):
    base = settings["reddit_url"].rstrip("/")
    page = read_json(base + "/api/v2/news?channel=broad&provider=reddit&view=items&page_size=100&sort=fresh",
                     timeout=5)
    if not page["publication_id"] or page.get("preview"):
        raise ValueError("No published Reddit selection")
    return reddit_discussion_feed([row for row in page["items"] if row["provider"] == "reddit"],
                                 "Выборка Reddit Compass", page["publication_id"])


def reddit_snapshot(path, today):
    days = sorted((p for p in path.glob("????-??-??/posts.jsonl")
                   if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.parent.name) and p.parent.name <= today),
                  reverse=True)
    if not days:
        return reddit_discussion_feed([], "Снимок Reddit Compass", "")
    snapshot = days[0]
    stamp = date.fromisoformat(snapshot.parent.name).isoformat()
    if snapshot.stat().st_size > MAX_BYTES:
        raise ValueError("Reddit snapshot exceeds the limit")
    rows = []
    with snapshot.open() as stream:
        for line_text in stream:
            row = json.loads(line_text)
            if row["snapshot_date"] != stamp:
                raise ValueError("Reddit snapshot date mismatch")
            if row.get("over_18") or row.get("stickied"):
                continue
            permalink = row.get("permalink") or ""
            if permalink.startswith("/r/"):
                permalink = "https://www.reddit.com" + permalink
            rows.append({**row, "discussion_url": permalink, "published_at": row.get("created_utc"),
                         "excerpt": row.get("selftext")})
    rows.sort(key=lambda row: row.get("num_comments") or 0, reverse=True)
    return reddit_discussion_feed(rows, "Снимок Reddit Compass", stamp)


def reddit_health(settings):
    base = settings["reddit_url"].rstrip("/") + "/api/v2"
    runs = read_json(base + "/runs?limit=8", timeout=5)
    run = next((row for row in runs if row["profile"] == "broad" and row["status"] == "complete"), None)
    if run is None:
        return {}
    rows = read_json(base + "/source-health?" + urlencode({"run_id": run["run_id"]}), timeout=5)
    reddit_row = next((row for row in rows if row["source_id"] == "reddit" and row["provider"] == "reddit"), {})
    return {"edition": run["snapshot_date"], "status": reddit_row.get("status", "unknown"),
            "count": reddit_row.get("count")}


def editorial(settings, today):
    file = Path(settings["editorial_file"])
    book = json.loads(file.read_text())
    published = {url_key(u) for u in book.get("published_sources", [])}
    items = []
    for p in book.get("pitches", []):
        if p.get("state") != "selected" or not p["since"] <= today <= p["through"]:
            continue
        item = candidate(p["title"], p["url"], source="Редакция", when=p["since"],
                         why=p.get("why", ""), action=p.get("action", ""))
        if item and item["url"] not in published:
            items.append(item)
    return {"edition": book["reviewed_on"], "items": items, "excluded": sorted(published),
            "research_domains":book.get("research_domains", []),
            "research_terms":book.get("research_terms", []),
            "plans": [dict(date=p["date"], label=line(p["label"], 180))
                      for p in book.get("plans", []) if p.get("date") == today]}


def words(title):
    return {t for t in re.findall(r"\w+", unicodedata.normalize("NFKC", title).casefold()) if len(t) > 3}


def distinct(items, excluded=(), count=2):
    selected, urls = [], {reddit_thread(url) or url for url in excluded}
    for item in items:
        links = {reddit_thread(url) or url for url in (item["url"], item.get("discussion_url")) if url}
        if links.intersection(urls):
            continue
        terms = words(item["title"])
        if any(terms and len(terms & old) / len(terms | old) >= .65 for old in (words(i["title"]) for i in selected)):
            continue
        urls.update(links)
        selected.append(item)
        if len(selected) == count:
            break
    return selected


def pitchable(item, policy, today):
    """Keep automatic pitches within the editorial source and subject selection."""
    host = urlsplit(item["url"]).hostname or ""
    if not any(host == d or host.endswith("." + d) for d in policy.get("research_domains", [])):
        return False
    if item.get("date") and not policy["earliest"] <= item["date"] <= today:
        return False
    terms = words(item["title"] + " " + item["why"])
    text = " " + (item["title"] + " " + item["why"]).casefold() + " "
    return any((" " + word + " ") in text or any(t.startswith(word) for t in terms)
               for word in policy.get("research_terms", []))
