# How Benka chooses ideas for the author's channel

**Design proposal · 10 December 2026**

When Denis opens the personal `tasks` topic, Benka should be able to answer “What would you write this week, and why?” The answer should name a reader, a question worth answering, the original evidence and something Denis can contribute. Choosing the idea opens a private writing card. Denis decides which version, if any, reaches an audience.

The first audience is the Russian Telegram readership of *AI Meets Reality*. The starting editorial question is where AI changes an actual task, decision or responsibility. A useful pitch might explain an engineering trade-off, test an expert's prediction against a case, or answer a recurring reader problem with a worked example.

## What the Office already has

The 09:30 Moscow tasks brief can show up to two pitches. Selecting one opens a revisioned private card that holds sources, the author's observations, a Russian Telegram draft and an English HackerNoon draft. The brief already reads Last30Days and published Broad stories from Reddit Compass. AI Digest also has its own optional post idea and can compare it with recent posts from the author's channel. AI Meets Reality keeps the publication register, source and claim records, channel playbooks, and the author's release process. [Tasks and writing cards](tasks-brief.md#preparing-a-draft-from-a-finding) · [AI Digest editorial rules](ai-daily.md#cases-learning-and-the-authors-next-post) · [Publication register](https://github.com/eiler2005/ai-meets-reality/blob/main/PUBLICATIONS.md)

The proposed addition is a shared selection step before those writing cards. In the reference example, Grok scouts X and develops rough notes, Hermes chooses angles, and five Claude Code agents specialize by platform. In My AI Office, the five sources supply the leads, Benka on Hermes recommends a story, and the destination's playbook guides the draft and the test. The pilot needs one editor and one publication destination.

```mermaid
flowchart LR
    sources["Five source outputs"] --> editor["Benka compares the evidence"]
    note["Denis's note or question"] --> editor
    editor --> pitch["Recommendation in tasks"]
    pitch -->|Denis selects| card["Private writing card"]
    card -->|Approved revision| release["Author's publication workflow"]
    release -->|Public link and reader response| editor
    pitch -->|Reason to pass or defer| editor
```

## Five sources, five editorial uses

| Source | What the editor reads | What it can contribute |
| --- | --- | --- |
| Telegram Digest | A completed edition from the approved broadcast-channel catalog, its coverage window and original post links. Follow a cited paper, announcement or case back to its publisher. | **A timely lead.** Who changed a practice, and why might our readers care? Retain the distinct links when several channels repeat it. [Channel digest layout](../reference/telegram-surfaces.md#telegram-digest-layout) |
| AI Digest | The latest confirmed 24-hour edition, its coverage and source arrows. Bring forward relevant real cases, the optional channel pitch or a question raised by Long View. | **What changed in AI.** Keep case, forecast and suggested experiment distinct. An existing channel pitch enters the same shortlist once. [AI edition](ai-daily.md) |
| AI thought leaders | The AI Meets Reality roster and dated reading reviews, mirrored in Project Radar. Reuse an eligible article from AI Digest's author section when available. Open the signed original and retain the passage behind the claim. | **A thesis or counterargument.** Pair an author's prediction with a test Denis could run. Attribute it to the person who wrote it. Bainbridge's 1983 paper is historical context. [Canonical roster](https://github.com/eiler2005/ai-meets-reality/blob/main/AI-THOUGHT-LEADERS.md) · [Office reader rules](ai-daily.md#what-the-project-radar-authors-are-writing) |
| AI Engineer: The Next Wave | Resolve `data/published/latest-weekly.json` and read the matching `data/exports/media/<publication-id>/pitches.jsonl`. Each row includes an original URL, engineering angle, takeaway, evidence confidence and release window. | **A method or case to reproduce.** Use a reviewed evaluation, systems decision or production case to design a small test. Keep the publication ID and check the primary material. [File contract](https://github.com/eiler2005/ai-engineer-next-wave/blob/main/docs/DATA_CONTRACTS.md) |
| Reddit Pulse in Reddit Compass | Read community signals from `GET /api/v2/reddit-pulse`. Pin the returned `signal_release_id` for subsequent reads. Keep the subreddit, date, discussion URL and linked target. For a broader trend, inspect member stories and evidence in a pinned Broad publication via `GET /api/v2/engine/trends`. | **The reader's question.** A complaint, workaround or repeated request can establish what people in those threads are asking. Upvotes and comment velocity help choose what to read. A factual answer needs its own evidence. The Office's existing Broad stories reader and the proposed Pulse input have different uses. [Pulse and trend contracts](https://github.com/eiler2005/reddit-compass/blob/main/src/reddit_compass/api/v2.py) · [Current Office reader](../../src/benka_integrations/tasks_sources.py) |

Denis can start from the other end with a rough note, a forwarded item or a project observation. Benka asks what the reader should learn, looks for a counterexample in the same sources and attaches the note to the chosen card. Personal detail stays private until Denis selects the part that may be used. An existing Ideas capture can be referenced by its original chain. [Ideas and promotion](../knowledge.md#ideas-and-promotion)

For example, consider the question “Does an AI assistant save time once someone checks its work?” Benka would look in Pulse for the task people struggle with, in the thought leaders' writing for a competing explanation, and in Next Wave for a measurement Denis could reproduce. Either digest might lead to the same original study. Until Denis times both the task and the review, his own time saving remains an open question.

## From a signal to a recommendation

1. **Read the editions available at the cutoff.** Record each source's release or edition, original publication date, observation time and coverage. The 09:30 brief can use the previous confirmed 10:00 AI Digest. Today's AI edition becomes eligible after confirmation. A missing export or failed read keeps its last successful date and an explicit coverage gap. A successfully checked empty feed is a quiet source.
2. **Group accounts of the same event.** Resolve canonical URLs, then check the actor, action, original work and date. A Telegram recap, Next Wave export and Reddit link to one evaluation share one evidence record. A Reddit practitioner describing a separate trial can add independent evidence for that trial. Two releases on the same broad topic can remain separate stories.
3. **Find the author's angle.** Write one sentence each for the reader's problem, what the evidence establishes, and what Denis can show or test. An attributed expert opinion can supply a good question. A vendor result keeps its attribution. A claim that depends on a missing original goes back for research.
4. **Choose what deserves attention.** Check the last 14 days of confirmed tasks pitches, AI Digest's 30-day repeat history, open cards and the author's publication register. Reopen a covered topic only with a specific new result, counterexample or audience question. Among viable ideas, prefer the clearest reader benefit and strongest author contribution, then timeliness and effort. State the reason for the first choice and what the runner-up still lacks.
5. **Put the decision in the author's hands.** The private brief shows a recommended headline, why now, a source arrow and one next action. Denis can select it, ask for more evidence, defer it until a named event, or pass with a reason. Selection opens the existing card. A later source or note creates a new revision. Approval applies to the exact public version in the destination's editorial process. [Writing workflow](tasks-brief.md#reading-a-signal-and-choosing-what-to-write) · [Author's publication process](https://github.com/eiler2005/ai-meets-reality/blob/main/docs/POST_PRODUCTION.md)

For the pilot, hold two private reviews a week, on Tuesday and Friday. Compare up to three candidates per review and recommend one when it earns its place. Count each newly shown pilot idea once per destination, up to two per platform per Moscow calendar week. The second pitch slot in `tasks` can carry a distinct runner-up within that cap. A later review can enrich an open card. A quiet review yields zero editorial cards.

## The card Denis would see

> **How I check that my AI digest actually arrived**
>
> **For** people running a scheduled AI assistant who need to know when its work reached the reader.
>
> **Why this one** We can show what happened in our own Office and give the reader a check to use on the next run.
>
> **What we know** On 10 December the 10:00 Moscow AI Digest entered the queue at 10:00:21. A screening step timed out and the run went to reconciliation at 10:09:47. After recovery, Telegram confirmed both parts at 10:40:46. [Recovery record](ai-daily.md#scheduled-edition-recovery-on-10-december-2026)
>
> **What Denis adds** Annotate the three timestamps with the check he made before retrying and the evidence he accepted as delivery.
>
> **First format** A short Russian Telegram post ending with “How do you check that your reader got the result?”
>
> **What to measure** Count replies that describe a concrete delivery check within 48 hours. Record how many comparable posts have a measurement at the same age.

This English rendering illustrates the proposed Russian card. The documented times support one case. Reader interest and the effect of the opening are hypotheses. Denis could select it in `tasks`, add the observation he wants to share and inspect the draft.

## Checking claims and testing what works

The evidence review has five questions. The first three apply to every pitch. The last two apply whenever a card claims a trend, reach advantage or repeatable publishing technique.

| Check | What the reviewer must establish |
| --- | --- |
| 1. Can we verify the wording and figures? | Open the original and locate the passage, table or first-party record. Check units, denominator, population, dates and comparison period. Correct a mismatched figure or withhold the claim. |
| 2. How far does the evidence reach? | Identify who observed what, at what maturity and under which conditions. Mark a personal experience, vendor report, forecast or causal claim explicitly. Seek a counterexample that would change the conclusion. |
| 3. Is the recommendation new to this audience? | Trace reposts back to their common origin. Compare the angle with the publication register. A useful follow-up names the new evidence or the reader question left open. |
| 4. What is the fair comparison? | For a community trend, compare distinct discussions over periods with comparable subreddit coverage. For a publishing technique, sample public posts from named peers, including ordinary performers. Use each author's same-platform, same-format median at the same post age. Record sample size, period and known promotions. A missing or zero baseline leaves the ratio unknown. |
| 5. Could a single hit or chance explain it? | Recheck after removing the strongest post. With enough comparable observations, shuffle format labels within author and period and compare the observed difference with the shuffled differences. Predeclare one change, one measure and a success criterion for a later test on the author's own channel. A small or confounded sample keeps the result provisional. |

Each platform keeps a short record of tested ideas. **Hypothesis** means there is a reason to try it. **Likely** means the pattern recurred in comparable observations and survived the outlier check. **Confirmed for this audience and format** requires a successful repeat on the author's account against the predeclared comparison. Store scope, date, supporting posts, contrary results and the next review. Transfer to another platform starts a new hypothesis.

## How one idea changes across platforms

These are proposed briefs for the same delivery case. The first pilot uses Telegram. The other rows describe what a destination editor would request if Denis chooses to expand.

| Destination | What the reader gets | What to look for, where available |
| --- | --- | --- |
| Telegram | A Russian first-person note, three checkpoints and a question readers can answer from experience. | Replies with a working check, forwards per 1,000 views at a fixed age. |
| LinkedIn | A manager's decision about who owns an automated handoff, with the case and a question for team leads. | Comments describing an actual team practice. Use the existing [LinkedIn playbook](https://github.com/eiler2005/ai-meets-reality/blob/main/editorial/playbooks/linkedin.md). |
| X | A short technical observation with the timeline and a link to the public evidence. | Replies that challenge or reproduce the check. |
| Threads | A conversation opener about the moment someone noticed an automation had stalled, followed by the author's example. | Replies with independent examples. |
| Instagram | A three-frame visual walkthrough of the run and its receipt using a sanitized diagram. | Saves relative to reach, when the author can supply both. |
| HackerNoon | An English case study once Denis has a reproducible procedure, his own observations and a second case or meaningful comparison. | Track submission, editorial decision and published URL separately. [Office long-form workflow](tasks-brief.md#preparing-a-draft-from-a-finding) |

For the Telegram pilot, Denis can supply a 48-hour snapshot from the channel's own statistics. Benka records counts, the age of the post and the median for recent posts of the same format measured at that age. Missing statistics stay unknown. At the next review, use Denis's reasons for passing to adjust topic selection and the observed reader response to choose one format experiment to repeat or retire.

## What a future implementation needs to retain

| Record | Minimum information and owner |
| --- | --- |
| Source observation | Producer, edition or release ID, original item ID and URL, discussion URL if different, author, event date if known, publication date, observation time, coverage and access scope. The producer owns the evidence. |
| Idea and decision | Stable idea ID, event and angle, evidence per claim, reader, why now, author contribution, suggested platform, next action, revision, owner decision with date and reason. The private Office card owns the work in progress. |
| Publication and result | Idea ID, platform, approved revision, public URL and publication time from the editorial register. Attach the metric, observation age, numerator, denominator, comparable set and learning. The destination owns the release and its statistics. |

Extend the existing tasks collector and revisioned desk with read-only inputs. For Next Wave, transfer only the selected release files across the Mac/Office boundary. For Pulse, use the versioned read interface. Source projects keep their databases and credentials. Confirmed editions, scoped article references and author-supplied metrics suffice for the Office. Private channel links and raw notes remain in the private card. The publication handoff includes only approved text and public evidence. [Source ownership decision](../adr/0013-compose-the-tasks-brief-from-owned-sources.md) · [Tasks desk](../../src/benka_integrations/tasks_editorial.py)

Use the source release and item IDs to make repeated imports idempotent. Bind choices to the owner, original private message and card revision. Recheck the revision before saving a generated draft so a new author note survives. Record decisions along the path from proposed to selected, deferred or passed, then drafted, approved, submitted where applicable, published and measured. A public URL confirms publication. The Telegram receipt in `tasks` confirms only delivery of the private brief.

## Pilot and decision to build

The local preview reads reviewed observations and an ordered shortlist from a private JSON file.
It can also read the current Next Wave media export and a saved Reddit Pulse response. It reports source coverage,
groups canonical URLs across inputs, and checks shortlisted ideas against available evidence and the optional
publication register. The editor supplies the angle and order. The preview hands off a single pitch only
when the operator explicitly names it.

```sh
python3 scripts/editorial-preview.py scratch/editorial-review.json \
  --next-wave ../ai-engineer-next-wave/data \
  --register scratch/editorial-register.json
```

In the review file, set `reviewed_on`, a `sources` map and a `pitches` list.
A reviewed source has an `edition`, a `through` date and `items` with an original `url` and optional
`published_at`. Mark a partly reviewed edition with `status: "partial"`. An unavailable source can carry a
`note`. The source keys are `telegram`,
`ai_digest`, `thought_leaders`, `next_wave` and `reddit_pulse`. A pitch has an `id`, editorial `event` key,
`title`, ordered `evidence` URLs, `why` and `action`. Put the primary source first. A saved Pulse list needs
the release date from its source in `release_date`. Supply `--pulse` to read that file.

Add `--select <id>` to print the chosen row for manual insertion into the existing editorial register's
`pitches` list. Keep the existing settings and update its `reviewed_on` to the selection date.
The row is valid for the review date. It carries the primary URL. The preview retains all supporting URLs,
which the author can attach to the chosen writing card. The command prints to standard output.
The operator owns the review cadence and weekly cap during the manual pilot.
[Tasks register format](tasks-brief.md#operating-the-pilot)

The tasks collector also reads the live Reddit Compass surfaces independently. It sends fresh
discussion angles through the existing shortlist and lets the owner request older findings
with their dates. The Office reads producer-exported raw selections when supplied. The source's
collection and release state appears in the private Reddit view. [Tasks source contracts](tasks-brief.md#where-the-information-comes-from)

| Step | Evidence to bring to the review |
| --- | --- |
| Rehearse on saved editions | Walk one item from each of the five sources to a card or a specific rejection. Include a shared original, an unavailable source, a reissued weekly export and a number that disagrees with its source. Verify the decision and date in each case. |
| Run four manual reviews over two weeks | Use the existing private desk. Log what Benka proposed, which idea Denis chose or declined, why and how long the choice took. Repeat one review with the same inputs and confirm it creates no second recommendation. |
| Review the outcome with Denis | Report unique ideas shown, selected and drafted as counts and fractions with their denominators. List actual public links and equal-age results where available. Continue if at least one selected idea became a draft Denis wants to use, all displayed factual claims trace to their originals, and the weekly cap held. Otherwise use the rejection reasons to revise the brief. |
| Automate the useful parts | After the pilot decision, connect the read adapters and private selection step incrementally. Verify one private choice through to the intended card. Consider another platform when its audience, editorial owner and measurement are known. |

The two-week cadence, Telegram-first scope and selection limits are starting assumptions for review. Deployment and public release are separate decisions for Denis.
