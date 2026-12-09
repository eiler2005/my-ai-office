# ADR-0013: Compose the morning tasks brief from sources that own the facts

- **Status:** Accepted
- **Date:** 2026-12-01
- **Context:** [Telegram surfaces](../reference/telegram-surfaces.md), [recurring schedules](../reference/schedules.md), [pilot design](../hermes/tasks-brief.md)

## Context

The owner wants one message with a short opening and expandable project details in the personal `tasks` forum topic every day at 09:30 Moscow
time, including weekends and days with no changes. The same assistant should answer questions
about individual projects. The work spans project commitments, writing ideas and optional
personal routines. Each has a different way to establish what actually happened.

Project Radar holds the accepted periods and due dates on a workstation that may be asleep.
The Office schedules Last30Days for 07:00 and saves its research when it runs. Reddit Compass distinguishes
collected discussions from stories selected for its published Broad edition. Its documented
operating mode currently uses manual releases. Both feeds may quote one original discussion.
[Office schedules](../reference/schedules.md) · [Reddit Compass operating mode](https://github.com/eiler2005/reddit-compass#readme)

## Decision

Use Hermes for the clock, authenticated conversation and delivery. A worker polls approved
sources and retains the time and scope of each successful observation. A second scheduled job
renders the brief from those observations at 09:30. It can tell the owner that a source could
not be checked, even on the first morning. The worker can render the whole message without a
model. A bounded model may suggest a writing angle from evidence already collected.

Each source keeps ownership of its records. Radar owns accepted commitments and their periods.
The editorial register owns decisions and published links. A calendar holds plans. The owner
or a practice log confirms actual activity. A chat request to see a status reads those sources.
Public posting and changes to commitments go through their respective workflows.

### Practices that informed the proposal

| Published example | How its author uses it | Choice for this pilot |
| --- | --- | --- |
| [Hermes daily briefing guide](https://hermes-agent.nousresearch.com/docs/guides/daily-briefing-bot) | A recurring, self-contained task assembles a small set of sections with source links. | Keep one recognizable format and let the reader open the underlying evidence. |
| [Hermes Personal Assistant](https://github.com/100yenadmin/hermes-personal-assistant) | Opt-in routines run lightweight prechecks before invoking the full agent. | Skip expensive research on quiet mornings and still send the agreed daily status. |
| [OpenClaw community morning brief](https://github.com/hesamsheikh/awesome-openclaw-usecases/blob/main/usecases/custom-morning-brief.md) | The author combines today's tasks with content ideas and outlines. | Include at most two sourced angles. Expand one into a draft only when selected. |
| [Notion Second Brain with n8n](https://github.com/paulgdl9/notion-second-brain) | The author's morning review reads goals and dated task completions. A weekly review looks back at execution. | Name the next action and use a recorded outcome to confirm completion. |
| [A Hermes user's operating routine](https://www.reddit.com/r/hermesagent/comments/1xwym92/what_my_hermes_assistant_actually_does_all_day/) | The author describes a Mac and an always-on host sharing observations through an Obsidian vault. | Let the workstation collect local facts when awake and let the VPS own the morning delivery. |

Two established methods help decide what enters the message. PARA distinguishes finite projects
from ongoing areas and reference material. Writing and exercise can be ongoing areas. A saved
thread is reference material until the owner chooses a result. GTD's clarification and review
steps give that result a next action and a time to revisit it.
[Tiago Forte on PARA](https://fortelabs.com/blog/para/) · [David Allen on GTD](https://gettingthingsdone.com/what-is-gtd/)

## Alternatives considered

| Approach | Trade-off |
| --- | --- |
| One model-driven cron reads every source and sends directly | Easy to prototype. A sleeping workstation, a slow search or a model failure would also delay the daily status. |
| Make the Office a second project and habit tracker | Fast local reads. Every due-date edit, acceptance and publication would need conflict resolution across two writers. |
| Forward both research digests into the tasks topic | Easy to configure. The reader would have to find the original story, recognize repeats and decide what to do with it each morning. |

## Consequences

The brief survives source outages and keeps facts attributable. The cost is a small versioned
poll contract, a private cache and one delivery receipt per day. Each new source needs a known
owner, an age policy and a definition of evidence. A missed send has an explicit recovery path.
The first rollout needs a verified private topic route and two mornings of comparison against
the sources. [Pilot and acceptance](../hermes/tasks-brief.md#pilot-and-acceptance)
