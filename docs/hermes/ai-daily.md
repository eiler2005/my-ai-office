# Daily AI briefing on Hermes

[Telegram surfaces](../reference/telegram-surfaces.md#daily-ai-digest-layout) ·
[Schedules](../reference/schedules.md) · [Operations](operations.md)

**AI Digest** is an opt-in, Russian-language editorial edition for its own personal Telegram
forum topic. It answers what materially changed in AI over the last day. It does not replace the
general channel digest, run its scoring weights, move its cursors, or use its published summaries as
evidence. The private config and cron registry determine whether the edition is active.

## Evidence and editorial rules

The worker reads raw posts from approved Telethon broadcast channels, including mixed-topic feeds,
and does not read direct messages or group chats. It inherits the existing digest's read-only scope
and exclusions. The private `ai_daily.channels` list can add explicitly reviewed AI publishers
without changing the general catalog. Each record requires a numeric channel `id`, a display
`name`, and `broadcast: true`, with an optional public `username`. The catalog's explicit
channel and folder exclusions still apply. Sources that fail are retried in smaller batches. The edition
caps reads at 500 messages per channel and requires at least 80% of the scoped channels to be read
without failure or truncation. Partial coverage above the threshold is visible in the edition.

Local Russian and English AI terms and source links select candidate evidence from the raw posts.
The shortlist deduplicates items, balances publishers, and admits at most 360 items or 540,000
characters. The edition distinguishes a capped editorial shortlist from the number of posts read.

Large shortlists are screened in batches of at most 60 items or roughly 60,000 characters, with
up to five candidate stories per batch. If a call times out or returns invalid data, the retry
starts with the configured reserve provider when available. A failed batch leaves completed
batches available. The private run report records the failed batch count and the edition shows
partial editorial coverage. If final editing fails, the worker can publish validated screening
drafts after checking their source references, evidence, recent edition history and story limit.
When editorial review is incomplete and no evidence-backed card survives, the run reports
`degraded` with `incomplete_editorial_review`. It leaves the edition available for recovery.

Eligible posts are published at or after the start and before the cutoff of the 24-hour window. A
recent repost or recap does not make an older event new. The worker also reads the local
Last30Days Personal Feed state at `/sources/last30/YYYY-MM-DD/*.json`. A standalone finding requires
a completed report and a dated public item within the window, from a snapshot generated in that
window. An undated Last30Days link can only support a link already found in a dated Telegram post.
The edition can run without a Last30Days snapshot. Its optional Project Radar section checks
specific public publishers directly.

Select up to 12 genuinely new or materially updated developments, with at most two standalone
Last30Days findings. Each card uses one to three evidence links and a distinct primary source.
Duplicate accounts of the same event form one card. Confirmed pilot and scheduled editions are
checked for repeats over 30 days. An update must say concretely what changed and cite new evidence.
The sections cover real applications, news and research, practice, learning, AI in business and
forecasts. Omit empty sections. Tag the event as Russia, international, mixed, or unspecified
from its subject, not the publisher's language. Do not force a regional quota. Attribute forecasts
and distinguish them from reported facts. An empty editorial selection does not generate a message.

### Cases, learning and the author's next post

- **Real applications** lead with up to three examples. Name the user or team, the actual task
  and the observed outcome. Label a deployment, pilot or completed test explicitly and attribute
  reported measurements. Each selected case needs a matching evidence excerpt in a cited post.
- **What to study** offers one named course, guide or worked example from the day's evidence,
  a skill to learn and an exercise with a deliverable. The name must appear in a cited source.
  The source arrow leads to the material or its announcement. When the evidence does not
  support a useful recommendation the entire learning section is omitted. There is no evergreen
  substitution or course quota. The same named resource is suppressed for 30 days.
- **Idea for the author's channel** offers at most one headline, a proposed comparison, a
  reader takeaway and a way to measure the result. It appears at the end of the private edition.
  Configure `ai_daily.editorial_channel_id` as a currently approved broadcast source. The editor
  compares up to 20 recent posts from that channel with prior edition pitches. If the comparison
  source is unavailable the other sections still run. An idea is a draft suggestion; the author
  controls publication in the public channel.

After the news selection, a bounded editorial review can revisit up to 12 sources mentioning
instructional material and 16 mentioning practical applications. It checks them against the
confirmed history. Repeated stories, unsupported outcomes and incomplete proposals are omitted.
An unavailable optional review leaves the validated edition available for delivery.

### Long View

The optional **Long View** column uses a concrete case from the current AI Digest to explain a
change that could play out over five to ten years in a profession, institution, market or culture.
It can use up to 16 confirmed stories from the preceding week for context, including validated
Project Radar articles when available. It uses only these inputs and the evidence already collected
for the current edition. Its opening names the observed case and links to the source. It then
explains who may change their behavior and why, followed by Benka's own conditional conclusion.
The model must cite one to three supplied references and provide a verifiable excerpt for the
opening case. Benka leaves that excerpt out of the Telegram copy.
The brief specifies separate length ranges for the headline, case, interpretation and conclusion,
and asks for a short verbatim excerpt that fits the validator's limits.

The existing daily job makes a single bounded editorial call when a validated edition is available
and at least seven days separate it from any scheduled Long View already frozen for delivery.
The column uses the same slot and immutable Telegram parts as the edition. A pending delivery
reserves its slot to avoid a second column while the first is being reconciled. Recent editions
also prevent reusing the same topic or case. If the editor finds no substantial argument, returns
unsupported content or fails, the daily edition still goes out. Previews can render the column
without sending or reserving a slot. Published pilots omit it.

### What the Project Radar authors are writing

Set `ai_daily.radar_reading` to `true` in the private Telethon catalog to enable this section
in the existing 10:00 Moscow edition. The [public roster](../../artifacts/telethon-digest/radar_readers.json)
mirrors 18 entries from Project Radar's reading list. Two entries are pairs. The worker checks
17 publishers representing 19 people. Lisanne Bainbridge's 1983 paper is an archival reference.
Only named authors who signed an article appear in its source line.

The worker checks RSS, Atom or a reviewed publisher listing, then opens the original article.
It requires the original publication time within the edition window, attributable authorship
and readable public text. A modification date alone, month-only academic listing, PDF-only link,
abstract, paywalled preview or mention of a roster member cannot qualify. Per-site fetch limits
bound the work. Private coverage records distinguish inaccessible publishers, unsupported links,
missing dates and capped scans from an editorial decision to select zero.

The editor reads up to eight full articles and returns at most two within the edition's 12-story
limit. Each card gives the main argument, one or two key takeaways, a practical implication or
limitation, and an arrow to the original. Each takeaway needs a matching excerpt from the body
before publication. If the same article appears in a Telegram story, the card can also credit
that source. The 30-day confirmed edition history suppresses repeated URLs. With no qualifying
article, the entire section is omitted. Publisher or editor failures leave the other sections
available. Replaying a frozen edition reuses its saved text.

To refresh the snapshot, run the following from the root of My AI Office with the sibling
Project Radar checkout available. Review changes in names and origins, check any publisher-specific
discovery in [radar_reading.py](../../artifacts/telethon-digest/radar_reading.py), then run the
Telegram tests before deploying the worker. The VPS reads the packaged roster.

```sh
jq '[.[] | {id, people, url}]' ../project-radar/src/project_radar/catalog/readers.json > /tmp/radar-readers.review.json
diff -u artifacts/telethon-digest/radar_readers.json /tmp/radar-readers.review.json
```

After review, copy the projection into the tracked JSON file. To disable only the author section,
set `ai_daily.radar_reading` to `false`. If replacing a single-file bind mount, recreate the
Telegram worker so it sees the updated file. The cron and topic use the existing configuration.

The forum topic title is **AI Digest**. To rename it, edit the existing private forum topic by
its stored ID and read the title back from Telegram. Previous message links and the cron's
ID-based destination then continue to refer to the same conversation.

## Reviewing subscriptions

The subscription review uses the existing Hermes Telethon user session. An operator enumerates
current broadcast dialogs, including archived channels, and samples the 20 most recent messages
per channel using the Telegram API. Explicit channel and folder exclusions apply before fetching
history. Private messages and group history are outside this review. Coordinate this one-off read
with the serial worker that owns the session.

The private export retains channel identity, read status, post date, post link and a short text
excerpt. Pass it and the reviewed folder catalog to
[`audit-ai-channels.py`](../../scripts/audit-ai-channels.py) with `--as-of`, `--catalog` and
`--output`. The report distinguishes dedicated, mixed, insufficient and no observed AI focus.
Each AI entry includes its regional focus and supporting posts. Six old catalog IDs were absent
from the initial API subscription list and appear separately in the report. The initial review
covered 625 live subscriptions. A separate watch list links to older material from channels with
too little recent evidence. The watch list does not expand the daily read scope. Very active
channels may have a short sampled history, while
quiet channels may have no recent evidence. Keep the report, exports, annotations and reviewed
supplemental channel IDs in private storage. Use `--annotations` and `--supplements` to reproduce
the editorial corrections and proposed additions before changing the private AI catalog.

## Scheduled, pilot, and preview

| Mode | Cutoff | Delivery |
| --- | --- | --- |
| Scheduled | The actual native slot at **10:00 Europe/Moscow**, even after a worker delay | Sends only to the dedicated allowlisted topic |
| Pilot | An explicit, timezone-aware non-future cutoff for the preceding 24 hours | Labels the edition as a pilot and sends to the same topic |
| Preview | The same explicit cutoff as a pilot, with `dry_run: "1"` | No send or edition history write. The rendered preview goes only to the private worker log |

The native job is `benka-telegram-ai-daily`. Its `telegram-ai-daily` registry entry enqueues only
`job_type: ai_daily` as its configured payload, using the existing Telegram worker's stream and
consumer group. The queue retains the scheduled cutoff separately from the editorial payload.
Older gateway images do not store that field, so the worker reconstructs a candidate using the
enqueue time and verifies it against the original slot-based run ID. It fails instead of guessing
if the identifiers disagree.

An operator can enqueue a preview with the existing queue API in the active runtime. Set
`AI_DAILY_PILOT_END` to an aware ISO timestamp and `AI_DAILY_REQUEST_ID` to a new stable operator
request ID. To publish an authorized pilot after checking the preview, use a different request ID
with the same cutoff and `dry_run: "0"`.

```python
import os

from benka_integrations.config import load_manifest
from benka_integrations.queue import connection, enqueue

config = load_manifest("/state/hermes/benka/schedules.json")
entry_id = enqueue(connection(config), config, "telegram-ai-daily",
                   "manual:" + os.environ["AI_DAILY_REQUEST_ID"],
                   {"mode": "pilot", "window_end": os.environ["AI_DAILY_PILOT_END"], "dry_run": "1"})
print(entry_id)
```

In the Telegram worker's private per-run log, record the terminal outcome and only treat message
IDs backed by confirmed delivery receipts as publication evidence. `empty` is a healthy editorial
run that selected nothing. `degraded` means the input could not support an edition and nothing was
sent. A degraded publishing run is surfaced in the reconciliation queue, with details in the
private worker log. If a delivery is uncertain, use the existing reconciliation path and inspect the target topic
before any manual replay. The edition freezes private HTML parts under `/app/state/ai-daily` and
uses stable per-part delivery IDs so re-enqueueing the same edition does not make a new message.

**When the 10:00 issue is missing**, check three records for the same Moscow slot. The native
cron's `last_status` covers enqueue. The worker's stream entry and private run log cover
collection and editing. The frozen edition and delivery journal confirm publication in the
configured topic. The 10:00 timestamp is the cutoff and start of processing. Delivery follows
editing. If a reviewed failure occurred before the edition was frozen and there are no part
receipts, replay the original scheduled envelope once through the serial Telegram worker.
Retain the original run ID and slot, link the recovery entry to the failed job, and verify
each message ID against its confirmed receipt. A pilot is a distinct edition.

## Enable or roll back

1. In the private Telethon catalog, add `"ai_daily": {"enabled": true, "topic_id": <topic ID>}`
   for a new topic in the configured personal supergroup. If the private Telethon bridge sets
   `AI_DAILY_DIGEST_TOPIC_ID`, it must match. Set only that exact destination on the Telegram
   worker's delivery allowlist. Do not add it to email or Signals manifests, or put a topic ID in
   a queue job. Rebind the worker manifest's existing activation receipt to its new hash.
2. Deploy the reviewed image and read-only Last30Days mount to the Telegram worker as authorized.
   Recreate the worker after replacing a single-file bind mount or changing its environment. Verify
   that the general digest's config, cursors, stream and delivery target are unchanged.
3. Generate the reviewed schedule entry and update the hash-bound schedule receipts. An active
   `production-schedules-refresh` takes the AI opt-in from the installed private catalog rather
   than an old restore. To avoid touching unrelated cron jobs on a scoped rollout, use
   `schedules.sync(..., activate=True, only={"telegram-ai-daily"})` in the gateway's cron context.
   Native cron remains `no_agent`, with local delivery and no direct Telegram send.
4. Verify the preview or authorized pilot, the actual topic receipt when sending, and the next
   10:00 Moscow run in native cron. Check that the ordinary Telegram digest still runs without an
   extra publication in its topic. Pilot and scheduled confirmation are separate evidence.

To roll back, pause the native job, disable the private `ai_daily.enabled` flag, remove its exact
route from the Telegram worker manifest, and rebind the affected activation receipts. Refresh and
sync the schedule to keep it paused after subsequent changes. Recreate only the Telegram worker if
its input mounts or environment changed. Keep confirmed receipts and the private edition state for
reconciliation. Do not remove published messages or restart unrelated containers as part of rollback.

## First production pilot

On 9 December 2026 the 23:07 Moscow pilot read 689 Telegram posts. It completed the read for
302 of 304 configured channel IDs, with posts from 130 channels and two unavailable IDs. The editor
received 157 candidates and selected 12 stories. No standalone Last30Days item qualified.
Telegram confirmed both HTML messages in the dedicated topic, with bold source names, clickable
links and disabled previews. Only the Telegram worker was recreated. The native registry showed
the five existing general digest slots and one AI slot due on 10 December at 10:00 Moscow.
Confirmation of that first scheduled edition is a separate observation.

On 10 December the Project Radar section was enabled on the existing Telegram worker. Its
production image passed 26 edition and publisher tests with networking disabled. The deployed
reader, renderer, tests and roster matched the local files by SHA-256. The registry showed
one AI job due at 10:00 Moscow and five enabled general Telegram slots.

### Scheduled edition recovery on 10 December 2026

The native cron enqueued the 10:00 Moscow issue at 10:00:21. A screening batch exceeded the model
deadline, and the worker moved the issue to reconciliation at 10:09:47. There was no frozen edition
or delivery receipt. After deploying the fix to the Telegram worker, the operator replayed the
original scheduled envelope with its original cutoff and run ID. All five screening batches
completed. The worker selected 11 stories, including one Project Radar article, and Telegram
confirmed both parts in the dedicated topic at 10:40:46 Moscow time. The operator recorded the
resolution against the failed queue entry and verified the next native slot.

### Long View production rollout

On 10 December the Long View rollout updated only `worker-telegram`. The final image
`benka-hermes:ai-long-view-4eb3804188247b` passed 31 AI Digest and Project Radar tests
with networking disabled. Before switching, the operator checked that the worker's queue was
idle and checksummed a cold backup of its state and Telethon session. The exact delivery
route and all six native Telegram slots remained in place. The next AI Digest was scheduled
for 11 December at 10:00 Moscow time. A private dry run completed with six news cards and
zero sends. It exposed an editorial length validation failure. The revised prompt passed
a separate editor and HTML rendering check using stories from a confirmed production issue.

To roll back the column, restore the pre-rollout Telegram image
`benka-hermes:ai-editor-recovery-31af7caa6bcd2c` from the saved private release record and
recreate only the Telegram worker with `--no-deps`. Preserve publication state and receipts.

## Quality checks

Use the [digest regression checks](../testing.md#digest-regression-checks) and exercise the AI
edition fixtures before updating the runtime. The focused suites are
[`test_ai_daily.py`](../../artifacts/telethon-digest/tests/test_ai_daily.py),
[`test_radar_reading.py`](../../artifacts/telethon-digest/tests/test_radar_reading.py) and
[`test_ai_daily_queue.py`](../../tests/hermes/test_ai_daily_queue.py).
Check approved versus excluded broadcast sources,
fixed time boundaries, delayed or legacy queue envelopes, accurate counts, insufficient coverage,
and stale or incomplete Last30Days reports. Inspect that each claim and update has evidence, repeated
coverage is merged, region is assigned by event, and source URLs do not expose credentials. Render
multi-part Telegram HTML with working links, balanced tags, and previews disabled. Verify that
the Long View omits quiet material, distinguishes evidence from opinion and skips a second
column during the seven-day interval, including during delivery recovery. A preview or
fixture test shows content and routing intent, not a confirmed Telegram receipt or a closed
[production acceptance gate](acceptance.md).
