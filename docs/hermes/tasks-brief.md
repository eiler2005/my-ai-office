# A daily brief in the personal tasks topic

The owner chose one Russian message in the personal Telegram forum topic `tasks` at 09:30
in `Europe/Moscow` every day, including quiet days. The source poll starts at 09:15.
The [schedule reference](../reference/schedules.md) describes the two Hermes jobs.

## Daily message format

The `tasks-html-v5` layout opens with each project's status and latest accepted
result. It shows the two earliest open commitments and up to three changes since
the previous confirmed issue. A deadline move includes both dates. A checkout
observation may identify a new revision. A reviewer’s attention note and the
operator’s next action each get a line when they contain different information.
Review-derived status carries the review date when Radar supplies it. On a
failed poll the entry shows the last observed status, result and open work with
their observation date. Overdue labels and next actions use fresh observations.

For example, consider a sample project whose review moved from 10 December to
12 December while it entered editing. Its row can show the accepted layout,
the transition to editing, the two dates, the diagrams flagged by the reviewer
and the meeting the owner plans to arrange. If the next poll fails, the row
retains the dated acceptance and describes the review as open at that observation.

The findings section links each chosen story to its source and uses the supplied
summary or editorial angle when available. An editorial pitch can also carry a
concrete use for the finding. Publication and edition dates are labeled separately.
Previously displayed research URLs
and feed editions are checked against the prior 14 days of confirmed issues.
The inline buttons select the same findings that appear in the text. Telegram
receives a single HTML message with link previews disabled.
[Telegram Bot API formatting](https://core.telegram.org/bots/api#html-style)

The owner can ask for deadlines, overdue items, a research summary or one pitch.
The admission hook checks owner and topic, reads the scoped source and answers in
the same thread. `tasks_brief.revise_today` updates the confirmed message and preserves
item order. Copies and edits have separate delivery receipts. The schedule registry
keeps the native Moscow-time slots for operational checks.

### Preparing a draft from a finding

The owner can select a pitch from the brief, attach a personal example, and open the
saved Russian Telegram draft. A card can also include a dated Hermes brief, a specific
Reddit Radar edition or Last30Days result, a direct discussion link or material from
another card. The long-form command compiles accumulated sources and observations into
an English HackerNoon draft that can be read in parts.

Selections, observations and both drafts live in a private, revisioned Redis card.
If an observation arrives during generation, the card must be reread before saving.
Buttons bind to the confirmed message, issue date and topic owner.
`benka-tasks-buttons` registers one callback handler on the shared Telegram adapter.
The personal profile verifies the route and records the choice. Publishing remains
part of the owner's editorial process.

## Where the information comes from

| Source | Read for the brief | What counts as a result |
| --- | --- | --- |
| Project Radar | Allowlisted projects, status and its origin, next action, agreed date and period, latest attempt and last successful check per source. | The project's nominated authority records acceptance for that specific period. A commit can show activity. |
| Last30Days on Hermes | Read the saved structured output of the 07:00 preset once. Use generation time, ranked themes, original URLs, successful query count and errors. | A dated research candidate. Report limited coverage when a source fails. If today's digest is missing, label the last available edition by date. [Persistence](../../artifacts/signals-bridge/last30days_persistence.py) |
| Reddit Compass / Reddit Radar | Read the active Broad edition through `GET /api/v2/engine/stories?channel=broad`. Pin its publication ID for the story detail and follow the original evidence. | The same edition on consecutive mornings counts once. [Release procedure](https://github.com/eiler2005/reddit-compass/blob/main/docs/MANUAL_RELEASE_RUNBOOK.md) |
| Reddit Pulse and Compass selections | Read Pulse with its signal release ID pinned and the Reddit-only items from Broad's published News view. Optionally read the producer's dated `posts.jsonl` export. Check the latest complete Broad run's Reddit source-health row independently. | A discussion carries the original post date and source label. A release built from old posts retains those post dates. A completed run can report zero Reddit records. |
| Editorial register | Recent pitches, decisions, drafts and published URLs. | Submission and publication each have their own state. A live link confirms publication. |
| Personal calendar or routines and interview practice log | Only the owner's enabled slots, the next exercise and a display-safe description. | A dated check-in for training, a saved answer or reviewed exercise for interview practice. |

### Reading a signal and choosing what to write

The compact research line answers three questions in one or two sentences. What happened,
why does it matter to an active project, and where is the original? A finding can be worth
reading even when it yields no pitch. For example, a Hermes user describes splitting work
between a Mac and an always-on host. That gives the operator a concrete comparison for Radar
polling while a laptop sleeps. This is a retrospective example of an original source.
[Author's account](https://www.reddit.com/r/hermesagent/comments/1xwym92/what_my_hermes_assistant_actually_does_all_day/)

On a typical morning suggest one original angle from project work and, when warranted, one
curated angle from Reddit Radar or Last30Days. Reuse the compact research line when it is also
the basis for a pitch. Each pitch needs an audience, a specific question
it answers, an original source and one feasible next step. Verify the source date separately
from the digest date. A discussion found in a 30-day window keeps its original date. Group by
original URL and underlying event, including reposts with
different URLs. Check the last 14 days of proposals and the publication register for coverage.
Revisit a story when there is a materially new finding and identify it. An empty section is fine.

A choice in the personal topic opens a private writing card. The card keeps its dated sources,
the owner's examples and both drafts. If the owner also wants a project deadline,
they create a period in Radar using its existing form, for example “publish one worked example
this week”, with the published URL as the acceptance criterion. The next poll picks up the
commitment. A later receipt for the morning reminder is kept separately from that published URL.

For the public Telegram channel, try one short post on days with a good angle. A second needs a
distinct subject and evidence. For HackerNoon, try one English, author-led case every three to
four weeks. The weekly step can be an experiment, an outline or a revision. The author selects
a pitch, develops a draft and approves the exact public version in the existing editorial
workflow. Track submission, editorial review and the published URL separately. A `tasks` brief
has permission only for its private topic.
[HackerNoon submission process](https://help.hackernoon.com/what-happens-when-i-submit-a-story-to-hacker-noon) · [Guidance on AI assistance](https://hackernoon.com/the-right-way-to-use-ai-on-hackernoon)

For interview prep, a possible starting cadence is two 25-minute sessions a week. Pick a
concrete output such as one recorded answer. Show a workout only for an agreed routine or
calendar slot. The owner can record completion afterwards. These lanes can be enabled one at
a time. An optional weekly recap fits inside the regular morning message.

The collector uses the existing private `reddit_url` for Pulse, published selections and
coverage. To include a producer-exported selection before it reaches Broad, place a finalized
Reddit Compass `posts.jsonl` under `data/tasks/editorial/reddit-snapshots/YYYY-MM-DD/`.
The newest available dated snapshot is read from the existing read-only editorial mount.
`tasks-reddit` shows the available sources and the state of the latest completed Reddit
collection. It labels an older selection as archival. New discussion pitches require an original
post from the last seven days, a match in the existing editorial register's `research_terms`,
and a concrete experiment or comparison. Short links and subreddit links to the same post count
once. The daily brief proposes at most two such discussions per Moscow calendar week and reuses
the existing buttons and private draft cards. [Editorial design](editorial-ideas.md)

## From a project to the topic

```mermaid
flowchart TD
    cron["Hermes cron · 09:15 poll"] --> poll["Source worker"]
    ask["Owner in the personal tasks topic"] -->|Refresh| poll
    radar["Project Radar on the Mac"] -->|Scoped project snapshot| poll
    feeds["Last30Days and Reddit Radar"] -->|Dated evidence| poll
    plans["Editorial register and enabled plans"] --> poll
    poll --> cache["VPS cache by source and project"]
    clock["Hermes cron · 09:30 brief"] --> render["Render from the latest observations"]
    ask -->|Show saved status| render
    cache --> render
    render --> delivery["Fixed tasks route and delivery receipt"]
    delivery -->|Select a dated idea| card["Private writing card"]
    ask -->|Add an example or an earlier post| card
    card -->|Save a revision| drafts["Telegram post and HackerNoon article"]
    classDef source fill:#f6f5fa,stroke:#8a829e,color:#262538
    classDef office fill:#f5f2fc,stroke:#6750ca,color:#262538
    classDef surface fill:#202035,stroke:#6750ca,color:#ffffff
    class radar,feeds,plans source
    class cron,poll,cache,clock,render,card,drafts office
    class ask,delivery surface
```

1. **Register the project privately.** Give it a stable key, display name, approved fields,
   an authority for each commitment, a period and its acceptance rule. The owner agrees a due
   date when one exists. Dates without a time run through the end of that day in Moscow.
2. **Poll at 09:15.** The collector calls a dedicated HTTPS endpoint on the Mac through the
   private tailnet. It verifies the deployment's certificate and sends a scoped bearer token
   with registered project keys. Only the collector mounts the token. The Radar dashboard
   listens separately on loopback. A sleeping Mac leaves the previous observation in the cache.
3. **Keep the last successful observation.** Record the requested and returned project keys,
   attempt time, result, last success and source revision per authority. If a scan is already
   running in the dashboard, the poll reads the bank and the heads of its own selected checkouts
   independently. Keep successful projects on a partial
   run. Mark a missed morning check stale. A fresh, open, dated period can be called overdue
   after its deadline. If the authority is an acceptance journal, say “acceptance unconfirmed”
   when the expected entry is missing. A paused or undated item has no overdue alert.
4. **Send at 09:30.** Register a separate job in the personal manifest and an explicit worker
   handler for each job. Hermes cron uses `no_agent` and local delivery to enqueue the slot.
   The brief has its own runnable worker capacity and reads the last saved observations even
   if collection hangs. Freeze the rendered text, target and daily ID before the worker calls
   the existing sender. Key scheduled delivery by profile, topic and Moscow date. Confirm it
   with the returned message ID. Reconcile an uncertain send before any retry. Recover a missed
   slot once on the same day. The next date gets its own brief, including unchanged mornings.

[Job registry](../../src/benka_integrations/job_registry.py) · [Schedule generation](../../src/benka_integrations/schedules.py) · [Worker dispatch](../../src/benka_integrations/pipelines.py) · [Delivery receipts](../../src/benka_integrations/delivery.py)

### Proposed Radar contract

The versioned read response carries small, display-safe facts. This synthetic example shows
the bank authority for one project. Different authorities within a project can have different
observation times and outcomes.

```json
{
  "schema_version": 1,
  "requested_at": "2026-12-01T09:15:00+03:00",
  "requested_projects": ["handbook"],
  "projects": [{
    "key": "handbook", "display_name": "Handbook",
    "status": {"label": "in progress", "source": "owner", "recorded_on": "2026-11-30"},
    "next_action": {"label": "Review the updated pages", "source": "review", "recorded_on": "2026-12-01"},
    "authorities": [{
      "key": "editorial-log", "result": "ok", "revision": "r17",
      "attempted_at": "2026-12-01T09:15:03+03:00",
      "last_success_at": "2026-12-01T09:15:04+03:00"
    }],
    "commitments": [{
      "id": "page-review", "period": "2026-W49", "due_on": "2026-12-03",
      "state": "open", "accepted_at": null, "authority": "editorial-log",
      "evidence_ref": "review-week-49"
    }]
  }]
}
```

Allow only reviewed labels, opaque evidence references and approved HTTPS links. Filesystem
paths, raw exports, private journals and unrestricted database access stay at the source.
Unregistered projects and invalid responses produce a scoped error. A cached revision retains
its original observation time on a failed check. Retain the date of the owner's decision or
review independently from the time the worker read it. An absent status is reported as unknown.

### Questions during the day

“How are my projects?” and “What is overdue?” read the timestamped cache. “Check the handbook
again” polls that registered key and returns the completed result to the same topic. “Summarize
Last30Days” or “What is new in Reddit Radar?” returns up to three sourced findings, their dates
and relevance, drawn from the named source's latest available output. “Give me two ideas” shows
pitches with evidence. “Expand the second” prepares a private outline.
Keep pitch references stable within the original message so a reply tomorrow selects the
intended pitch. Give manual requests their own identity from the trusted incoming message.

The personal `benka_run` tool accepts `tasks-status`, `tasks-overdue`, `tasks-refresh`,
`tasks-ideas`, `tasks-last30`, `tasks-reddit` and `tasks-outline`. For writing it also accepts
`tasks-author-context` and `tasks-save-draft` with the current story and revision. Cached replies return
their text immediately. A refresh enqueues the selected project and sends the final result to
the fixed route. The gateway checks platform, chat, thread, owner and incoming message ID.
Match the private forum and thread mapping against the worker's outbound allowlist before
activation. A topic title or a destination typed into a prompt cannot establish that match.
[Profile tools](../../src/benka_integrations/plugin.py) · [Recorded topic map](acceptance.md#the-map-and-where-the-ids-came-from)

## Operating the pilot

The [worker Compose file](../../deploy/hermes/compose.tasks.yaml) has two services with
independent queues. The collector reads the current Broad publication and the saved Last30Days
JSON through a read-only mount. An operator maintains editorial selections and optional dated
plans in the private `data/tasks/editorial/queue.json` file. A pitch has a reviewed date range,
title, source URL and next action. Expired pitches drop out automatically. Store recent
published source URLs in `published_sources`. For automatic channel pitches configure
`research_domains` and `research_terms` to match approved sources and the reader's interests.
The source-specific on-demand views can show the wider feed with attribution. A plan uses a
date and a short label.

The [operator installer](../../scripts/prepare-tasks-brief.py) takes the deployment state root
and a private input directory. Populate it with `sources.json` (project keys, reviewed labels,
HTTPS poll URL, Last30Days preset and Reddit base URL), the peer certificate `radar-ca.crt`,
`radar-token` and an initial `editorial.json`. Its default mode checks the live map, owner
and activation receipts. With `--apply` it takes a consistent private configuration snapshot,
binds the updated manifests to that snapshot and configures the two workers. Start the workers
with their verified image, poll once, inspect the preview and verify one receipt in the private
topic. Synchronize just these two names with `schedules.sync(..., only={"tasks-poll","tasks-brief"})`.
The daily slot uses the Moscow date. Missed slots may be enqueued again on that same date.
The sender freezes the content and reconciles ambiguous Telegram responses.

### Reddit Compass rollout on 12 December 2026

The tasks workers and gateway moved to `benka-hermes:tasks-reddit-174048c8798e`. The candidate
passed 377 regression checks and the native Hermes contract in an isolated VPS rehearsal.
The deployment kept a checksummed cold snapshot and the previous image selections.
The gateway returned healthy and the dashboard returned HTTP 200 after recreation.

A poll through the production queue refreshed both Reddit projections. Each yielded 99
discussion cards after deduplication within that projection. Both projections showed
17 November as the newest original post date. The completed collection for 11 December
reported zero Reddit records. The private preview showed three archived discussions.
The 12 December morning edition and its receipt matched their pre-rollout records.
Native cron showed the next poll and brief on 13 December at 09:15 and 09:30 Moscow time.

## Pilot and acceptance

1. **Contract rehearsal.** Share a synthetic fixture between Radar and Office. Cover overdue at
   Moscow midnight, a previous period accepted late, a paused period, stale and first-run data,
   a partial scan, duplicate source stories and a repeat of the same delivery slot.
2. **Two morning previews.** Compare the rendered result with the bank and both feed outputs.
   Include a sleeping workstation, a reused Broad edition and a quiet day. Review what the
   message reveals to members of the selected topic.
3. **First live delivery.** Confirm the private route and send one authorized brief. Verify its
   Telegram message ID in that exact topic. Repeat the same slot and confirm one receipt.
   Ask for one project from the topic and check the returned scope and timestamps.
4. **Seven-day pilot.** Account for each of the seven daily slots, including the weekend.
   Compare overdue claims to their authorities. Count ideas the owner selected and repeated
   topics that slipped through. Start with projects, then add editorial and optional routines
   as their sources become available. To roll back, pause the two jobs and remove the private
   delivery route while preserving the cache and receipts for reconciliation.

## Checking a completed week

Use the [December review](acceptance.md#scheduled-services-review-2026-12-12) as a worked example.
Keep operational evidence private and publish aggregate counts only.

1. For each Moscow date, check the enabled scheduler slots against the poll and brief
   streams. Verify worker completion separately. Retain the original attempt when a
   later recovery succeeds.
2. Compare the frozen brief and delivery record by date and destination. Require
   confirmed status, a message identifier and a send timestamp. Count dates separately
   from message parts. An older edition may lack structured project snapshots.
3. When a project changes after breakfast, refresh only its approved project key with
   the poll worker. Inspect the bank observation time, open periods, labels and due
   dates. Compare a local render to the bank. Verify the frozen brief and receipt are
   unchanged. A poll check never requires a resend.
4. Check the generation date of each research source independently of the poll time.
   Inspect the fourteen-day history and published-source exclusions before adding an
   editorial suggestion. Preserve prior decisions, keep a private snapshot, and
   preview dated plans on the intended day. Record any missing source coverage.
5. Verify the next scheduled slots and leave genuine inbound routing, reader selection
   and editorial publication as separate checks.
