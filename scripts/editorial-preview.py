#!/usr/bin/env python3
"""Prepare a private editorial review and an explicitly selected tasks pitch."""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SOURCES = ("telegram", "ai_digest", "thought_leaders", "next_wave", "reddit_pulse")


def canonical(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Expected an HTTPS reference without credentials")
    host = parts.hostname.lower()
    if host in {"old.reddit.com", "www.reddit.com", "reddit.com"}:
        match = re.match(r"/(?:r/[^/]+/)?comments/([a-z0-9]+)(?:/|$)", parts.path, re.I)
        if match:
            return f"https://www.reddit.com/comments/{match[1].lower()}"
    if host == "redd.it" and re.fullmatch(r"/[a-z0-9]+/?", parts.path, re.I):
        return "https://www.reddit.com/comments/" + parts.path.strip("/").lower()
    query = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith("utm_") and key.lower() not in {"fbclid", "ref_src"}]
    fragment = parts.fragment if parts.path.endswith(".md") else ""
    return urlunsplit(("https", parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), fragment))


def read_next_wave(root):
    pointer = json.loads((root / "published/latest-weekly.json").read_text())
    release = pointer["publication_id"]
    if not re.fullmatch(r"weekly-\d{4}-\d{2}-\d{2}-r\d{8}T\d{6}Z", release):
        raise ValueError("Unexpected Next Wave publication ID")
    export = root / "exports/media" / release / "pitches.jsonl"
    rows = [json.loads(line) for line in export.read_text().splitlines() if line.strip()]
    if any(row["publication_id"] != release or row["schema_version"].split(".")[0] != "1"
           or row["window"]["until"] != release[7:17] for row in rows):
        raise ValueError("Next Wave export does not match the selected release")
    return {"edition": release, "through": release[7:17], "items": rows}


def read_pulse(path):
    snapshot = json.loads(path.read_text())
    release = snapshot["signal_release_id"]
    if not release:
        raise ValueError("Pulse snapshot has no release ID")
    return {
        "edition": release,
        "through": snapshot["release_date"],
        "items": [
            {**item, "url": item["discussion_url"], "claim_scope": "Community discussion"}
            for item in snapshot["items"] if item.get("discussion_url")
        ],
    }


def preview(data, inputs, register):
    cutoff = date.fromisoformat(data["reviewed_on"])
    coverage, evidence = {}, {}
    for source in SOURCES:
        entry = inputs.get(source)
        if not entry or not entry.get("edition"):
            coverage[source] = {"status": "unavailable", "note": (entry or {}).get("note", "")}
            continue
        through = date.fromisoformat(entry["through"])
        if through > cutoff:
            coverage[source] = {"status": "after_cutoff", "through": entry["through"]}
            continue
        stale = (cutoff - through).days > {"telegram": 2, "ai_digest": 2, "thought_leaders": 14,
                                           "next_wave": 14, "reddit_pulse": 7}[source]
        status = "stale" if stale else entry.get("status", "available" if entry["items"] else "quiet")
        coverage[source] = {"status": status, "edition": entry["edition"], "through": entry["through"],
                            "items": len(entry["items"]), "note": entry.get("note", "")}
        if stale:
            continue
        for item in entry["items"]:
            published = item.get("published_at")
            if published and date.fromisoformat(published[:10]) > cutoff:
                continue
            url = canonical(item["url"])
            evidence.setdefault(url, {})[source] = item

    published = {canonical(url) for url in register.get("published_sources", []) if url}
    ready, held, seen_events, seen_leads = [], [], set(), set()
    for pitch in data["pitches"]:
        links = [canonical(url) for url in pitch["evidence"]]
        event = pitch["event"]
        if not links or not all(url in evidence for url in links):
            held.append({"id": pitch["id"], "reason": "missing_current_evidence"})
        elif links[0] in published:
            held.append({"id": pitch["id"], "reason": "covered_in_publication_register"})
        elif event in seen_events or links[0] in seen_leads:
            held.append({"id": pitch["id"], "reason": "duplicate_event"})
        else:
            seen_events.add(event)
            seen_leads.add(links[0])
            ready.append({**pitch, "sources": {url: sorted(evidence[url]) for url in dict.fromkeys(links)}})
    return {"reviewed_on": data["reviewed_on"], "coverage": coverage, "unique_evidence": len(evidence),
            "recommended": ready[0]["id"] if ready else None, "shortlist": ready[:3], "held": held}


def selection(report, pitch_id):
    pitch = next((p for p in report["shortlist"] if p["id"] == pitch_id), None)
    if pitch is None:
        raise ValueError("Selection must refer to an eligible pitch in this preview")
    day = report["reviewed_on"]
    return {
        "reviewed_on": day,
        "pitch": {
            "state": "selected", "since": day, "through": day,
            "title": pitch["title"], "url": pitch["evidence"][0],
            "why": pitch["why"], "action": pitch["action"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="Local JSON with reviewed evidence and ordered pitches")
    parser.add_argument("--next-wave", type=Path, help="Next Wave data directory")
    parser.add_argument("--pulse", type=Path, help="Saved Pulse API response with its release_date")
    parser.add_argument("--register", type=Path, help="Existing private tasks editorial register to check")
    parser.add_argument("--select", help="Print one human-selected tasks pitch for manual handoff")
    args = parser.parse_args()
    try:
        data = json.loads(args.review.read_text())
        inputs = dict(data["sources"])
        for source, path, reader in (
            ("next_wave", args.next_wave, read_next_wave), ("reddit_pulse", args.pulse, read_pulse),
        ):
            if path:
                try:
                    inputs[source] = reader(path)
                except (OSError, KeyError, TypeError, ValueError):
                    inputs[source] = {"note": "The provided release could not be read or validated."}
        register = json.loads(args.register.read_text()) if args.register else {}
        report = preview(data, inputs, register)
        report["publication_register_checked"] = args.register is not None
        result = selection(report, args.select) if args.select else report
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Editorial preview failed ({type(error).__name__}): {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
