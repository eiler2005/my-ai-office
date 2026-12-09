# Hermes Agent 1.0.0 upgrade plan for My AI Office

**Status on 2026-12-09 — Olympus is active in production.** It passed 372 Linux regressions,
the native contract and Redis recovery. The previous and candidate images read identical counts
from independent copies of current state. The owner deferred the inbox exchange until available
and authorized the complete switch. [Production check](acceptance.md#olympus-production-switch-2026-12-09)

| Item | Evidence |
| --- | --- |
| Starting release | Benka's gitlink points to `v0.23.3`, commit `caafe5389ae585ef77387a962aee05b1bcf17029`. Verify each service's running image during inventory. |
| Target | The annotated `v1.0.0` tag peels to `2e0157dd930767521e3f9ed1a7f61a7b59a0576d`. Use that commit for the source and install stamp. |
| Change under review | The containerized Hermes runtime, its Python lock, dashboard assets, Benka plugins and tests. The host already has its intended Docker version. |
| Owners | The release operator prepares, tests, snapshots and switches services. Denis authorizes production activation and verifies the owner-facing Telegram exchange. |
| Current acceptance | Local and isolated VPS comparisons and production switch complete. The owner exchange, per-topic delivery and 48-hour observation remain open. [Production record](acceptance.md) |

## What changes for Benka

Upstream's release notes cover changes since 0.23.0, including intervening patches. The engineering
comparison for this rollout starts at **0.23.3**. [Official release](https://github.com/NousResearch/hermes-agent/releases/tag/v1.0.0) · [Exact upstream comparison](https://github.com/NousResearch/hermes-agent/compare/v0.23.3...v1.0.0)

| Area | Finding from the two tags | Action for this rollout |
| --- | --- | --- |
| Build and version identity | Python 3.14 is supported. Olympus package metadata still reports `0.0.0`. The current lock fails `uv lock --check` with the target source. | Regenerate the Benka lock in the candidate tree. The trial added `defusedxml`, `qrcode` and `pypng`. Review the whole diff, keep the Pillow override, build frozen, and check the exact version and commit. |
| Web search and model routing | The tagged OpenAI web provider still probes the active home's `auth.json`. A routed personal profile uses a shared Codex login. Benka's patch applied cleanly and its synthetic native search contract passed. | Carry the reviewed patch. Verify the provider-executed search event on Sol and the returned source. Check auxiliary Qwen routing separately from interactive failover. |
| Dashboard | The upstream image builds the dashboard into `hermes_cli/web_dist` and the redesigned Webapp into a separate `apps/desktop/dist-webapp`. Benka currently packages the former. | Exercise the actual authenticated entry URL, static assets, API and WebSocket on Linux. If it selects the Webapp, include the required built asset tree or explicitly select the supported dashboard route and repeat the panel test. |
| Cron, restart and delivery | Native cron changed transfer/resume handling for missed runs and timezone handling. A healthy ticker can enqueue work while the sender still fails on its read-only home. | Follow an occurrence from the Moscow slot through the stream, worker and Telegram receipt. Compare the next slot after a restart. Count a quiet Signals run by its evaluation outcome. |
| Sessions and delegation | Olympus provides restartable delegated work. Benka bounds a delegated step and stores conversations per profile. | Exercise resume on a copy, confirm cross-profile isolation, and retain the configured child limit. Review cache and auto-resume settings for unintended extra calls. |

[Target Python requirements](https://github.com/NousResearch/hermes-agent/blob/v1.0.0/pyproject.toml) · [Image build](https://github.com/NousResearch/hermes-agent/blob/v1.0.0/Dockerfile) · [Native web provider](https://github.com/NousResearch/hermes-agent/blob/v1.0.0/plugins/web/openai_native/provider.py) · [Native cron](https://github.com/NousResearch/hermes-agent/blob/v1.0.0/cron/jobs.py)

## 1. Establish the baseline

1. Inventory the live Compose projects and exact image IDs, including gateway, dashboard, wiki, six
   standard workers and the separate tasks project if installed. Record restart counts, start
   times, network membership, disk and memory headroom. Record the same identifiers for the four
   neighboring projects so the operator can compare them after the switch. [Host inventory](inventory.md)
2. Record each routed profile, allowed Telegram topic, configured model/effort, last confirmed
   output, and latest successful search. Compare the live job registry with the reviewed source,
   including external Signals rule files, enabled Last30Days preset and tasks schedule.
   Record the next Moscow slots, per-stream pending counts, oldest pending job, last delivery
   receipts and known source-access failures. Keep identifiers and message bodies in private records.
3. Identify the **actual source tree behind each running image**. The December tasks pilot includes
   plugins, workers and Compose definitions in the working tree. Reconcile them with the deployed
   tree before exporting. A clean checkout of an older commit can silently omit an active feature.
4. Choose a switch window between publishing slots. Measure the time needed to restore and verify
   the old image on a copy. Use that time and the next due slot to set a decision deadline with
   the operator. Record the window, expected missed slots and rollback image IDs.

**Exit evidence:** private inventory, queue baseline, verified feature list, timing and restorable
image set. An unexplained difference in active features goes back to inventory.

## 2. Assemble the candidate in a separate checkout

1. Start from the reconciled Benka tree and initialize its submodule. Fetch the exact target,
   verify its peeled commit independently, and check it out in the candidate worktree.

   ```bash
   git -C vendor/hermes-agent fetch origin tag v1.0.0
   git -C vendor/hermes-agent rev-parse 'v1.0.0^{commit}'
   git -C vendor/hermes-agent switch --detach 2e0157dd930767521e3f9ed1a7f61a7b59a0576d
   uv lock
   uv lock --check
   uv sync --frozen --extra test --extra hermes --no-dev
   ```

2. Update the install stamp in `deploy/hermes/Dockerfile` and the default expected pair in
   `scripts/verify-hermes-contract.py` together. Review the dashboard build stage and shared-auth
   patch against the tag. Confirm that externally managed updates, non-root execution and resource
   limits still apply. Keep the existing personal/work/family/sandbox permissions.
3. Explicitly stage only reviewed paths, including the gitlink and lock. The packager reads the
   **Git index**, so check its file list against the deployed pilot. Export and retain the printed
   candidate tree ID. Use a new private archive path for each distinct tree.

   ```bash
   git diff --cached --stat
   python3 scripts/package-hermes-candidate.py /private/path/olympus-candidate.tar.gz
   ```

## 3. Run the compatibility tests

Use the project runner for both releases. It creates a temporary Hermes home and runs each
functional suite in its own interpreter. Apply the integration patch and generate the release
stamp in the disposable target source when testing outside Docker. Run the native contract once
per interpreter and supply the expected release from the verified tag.

```bash
.venv/bin/python scripts/test-hermes.py
.venv/bin/python scripts/verify-hermes-contract.py --expect-release 1.0.0 2e0157dd930767521e3f9ed1a7f61a7b59a0576d
python3 tests/upgrades/hermes_state_roundtrip.py "$BASELINE_PYTHON" "$CANDIDATE_PYTHON"
```

| Local evidence on 2026-12-09 | v0.23.3 | v1.0.0 |
| --- | ---: | ---: |
| Hermes integration tests | 193 | 193 |
| Mail / Telegram Digest / Signals and Last30Days / Wiki | 19 / 21 / 113 / 26 | 19 / 21 / 113 / 26 |
| Total passed | **372** | **372** |
| Native contract | Passed on the pinned checkout | Passed on stamped, patched target source |

The five Monday cases use native Hermes cron to reload the prepared jobs, calculate the next Moscow
occurrence from a stored UTC timestamp and execute Benka's generated script twice against synthetic
Redis. Each case checks one queue entry with the correct stream and payload. The separate
two-interpreter test seeded personal/work transcripts and active/paused jobs on 0.23.3, reopened and
appended on 1.0.0, reopened a second time and recovered the original snapshot on 0.23.3.
Both local interpreters used SQLite 3.50.4 with the upstream DELETE-journal fallback. The native
state facade raised a deprecation warning. Verify the linked SQLite and journal mode in the Linux
image and track the switch to the supported storage interface in a later compatibility review.

## 4. Rehearse on the shared VPS

1. Transfer the reviewed archive to a fresh directory beneath `/opt/benka-hermes/candidates/`.
   Extract preserving Git file modes as described in the [runtime rehearsal](operations.md#runtime-upgrade-rehearsal).
   Verify `CANDIDATE_TREE` against the export. Check disk headroom for two images plus snapshot
   and restore copies. Use the existing limited Buildx builder.
2. Run `scripts/run-hermes-vps-tests.sh "$CANDIDATE_DIR"`. Retain the report for the exact tree
   in `/opt/benka-hermes/reports/`, per-suite counts, native result, Redis restart result,
   standby manifest output and both image IDs. Inspect failed or skipped cases before promotion.
3. Mount a **disposable private copy** of a consistent runtime snapshot at a writable
   `HERMES_HOME` in an offline candidate container. Bind the reviewed
   [state verifier](../../scripts/verify-hermes-state.py) read-only and invoke it with the image's
   Python. Keep the source snapshot immutable. Verify per-profile session continuity, message
   contents on known examples, job IDs, flags, next runs, cursors and receipt journals. Restore an
   independent copy with the previous image and measure recovery time.
4. Test the dashboard on the isolated rehearsal endpoint with the [panel verifier](../../scripts/verify-hermes-panel-vps.py).
   Use separate private fixtures for bot, Redis and provider probes. The production gateway remains
   the sole owner of its bot token and live cron during rehearsal.

### Acceptance by user-visible workflow

| Surface | Scenario | Evidence required for promotion or live observation |
| --- | --- | --- |
| Telegram gateway | Owner message to personal, reply in existing thread, dedicated work topic, unrelated identity/topic. Ask for the Hermes version. | Correct profile and thread, history continues, version comes from `benka_status`, unauthorized action refused. Fresh inbound and reply verified by the owner in Telegram at the switch. |
| Models and public search | Ordinary turn on Sol 6.2 medium. Simulate primary failure in rehearsal. Run one bounded task. Ask for current SF weather with observation time and source. | Effective provider/model/effort from runtime evidence, Qwen3.8 Flash on injected outage and bounded work, one allowed child at most. A successful native search event plus a cited observation. |
| Morning releases | Exercise the Moscow Monday boundary for Telegram, both inboxes and Last30Days. Retry an already handled slot. | Expected schedule and target per domain, confirmed message ID for each publishable run, one delivery per part. Retried slot resolves to the same entry/receipt. |
| Signals | Expand reviewed external rule files, mix enabled and disabled rules, evaluate a match, no-match, overlapping rules, an inaccessible source and a repeated publication. Include contract rollover/chart fallback. | Correct source and rule evaluated, expected alert and attribution, suppression of duplicates, visible reason for inaccessible source, confirmed delivery for a match. Keep the previously recorded denied private source separate. [Signals rules](../tradingview-signals-design.md) |
| Tasks pilot | Project poll at 09:15 and brief at 09:30 MSK, source outage, retry, owner button, cross-topic button, same-message edit. | Dated cached data on outage, one issue for the slot, authorized callback, correct topic/message/format retained. Match the live pilot inventory. [Tasks brief](tasks-brief.md) |
| Knowledge and maintenance | Allowed capture, work/personal separation, search by known fixture, duplicate ingest, RAG refresh and weekly maintenance on a copy. | Expected wiki path and scope, retrieval after indexing, embedding identity and dimension 3072 retained. Restore preserves vault and index. |
| Queues and sender | Restart disposable Redis with one pending item. Simulate an interrupted send and read-only worker gateway home. | Completed work deduplicates, uncertain work enters reconciliation, confirmed receipt includes message ID. No automatic replay of ambiguous sends. |
| Panel and host | mTLS, password, cookie flags, assets, authenticated API, gateway visibility and single-use WebSocket ticket. Check neighboring services. | Negative/positive access cases pass. Neighbor image IDs, start times and ports match inventory. [Panel checks](panel.md) |

### Telegram cron acceptance for every scheduled topic

The 17:00 digest previously reached Redis on time while the sender failed before Telegram accepted
either part. Use the same evidence that established recovery then: the nominal source window,
worker outcome, per-part receipts and an independent read of the destination thread.
[Incident and recovery](acceptance.md#recovery-of-the-1700-msk-telegram-digest)

**Before switching**, compare the reviewed schedules with the *running* native jobs by name, ID,
expression, timezone, enabled flag, script, worker stream and configured thread. Look for live
manual corrections missing from the source, stale jobs after renames and two schedulers owning
one slot. Account for each intentional difference before regenerating jobs. Project the next
seven days in Moscow time to exercise weekday, weekend and weekly rules. Check actual elapsed
slots against whatever private history is retained and record gaps in coverage.

| Destination | Occurrences to check (MSK) | What counts as a successful outcome |
| --- | --- | --- |
| `telegram-digest` | 08:00, 11:00, 14:00, 17:00, 21:00. Include Sunday evening → Monday morning and the 14:00–17:00 window. | Configured folders and allowed channels were read for the nominal window. Compare coverage with a healthy run. A publishable digest has all ordered parts in the configured thread. For a quiet slot record successful source reads and the explicit empty/below-score outcome. |
| `inbox-email` | 08:00, 13:00, 16:00, 20:00 | Poll cursor and digest window belong to the personal mailbox. Check morning, interval and evening output against the configured topic. |
| `work-email` | All eight reviewed slots between 08:30 and 19:00 | Use the exact minutes from the live work configuration. Match the work stream and receipts to the work topic, including when a personal digest runs nearby. |
| `signals` | Every five-minute evaluation plus any configured day/time-specific publications | Compare enabled inline and external rules and their source permissions. Count matches, no-matches, deduplications and access errors separately. Follow a known match through text/media delivery and repeat it on a copy. Hourly cleanup has its own internal outcome. |
| `last30daysTrend` | 07:00 for the enabled preset | The reviewed preset and its allowlisted thread agree. Every expected part appears in order, and any degraded source is recorded. |
| Personal `tasks` | 09:15 poll, 09:30 brief where installed | The poll updates the private cache. The brief produces one message even on a quiet morning. Edits and repeated callbacks reference the original message. |

Use the live registry to add any further scheduled destination to this table in the private run
record. For each due slot log **topic, nominal time, native job ID, stream entry/run ID, worker
result, source coverage, expected/confirmed parts, Telegram message IDs and disposition**.
Match the IDs to the target chat **and** thread. Use a read-only history check so the verification
itself produces no messages. Keep raw identifiers in the private record. [Schedule reference](../reference/schedules.md)

**If a topic stays silent**, trace the first missing piece. A missed native occurrence points to
job ownership, enablement or time calculation. An enqueued job points next to the correct
consumer group, pending age and worker result. For a read failure check the Telethon session,
allowlisted folders, cursor and nominal window. For a send failure check the worker image,
virtualenv CLI, writable temporary home, uploads/log mounts and destination allowlist.
For a partial or uncertain send, compare receipts and topic history before recovering only the
confirmed missing work. Preserve the original slot, source window and reconciliation entry.

**Sign-off:** repeat the slot comparison after a gateway/worker restart in rehearsal and for
every naturally due slot in the 48-hour production window. Record quiet, failed, uncertain and
delivered outcomes separately. A manually sent replacement can resolve a missing issue. Close
the scheduling defect only when the next natural occurrence succeeds through the same path.

## 5. Switch and decide

1. After the candidate passes rehearsal, obtain the production activation instruction. Confirm the
   previous runtime and tasks images are locally available. Record a UTC/MSK checkpoint, pending
   jobs, Telegram update position and receipt high-water marks.
2. Quiesce the current Benka writers. Stop intake and cron, drain in-flight jobs where possible,
   then stop affected workers and other writers to the snapshotted data. Account for gateway-bound
   dashboard namespaces and the separate tasks workers. Verify shutdown and take a fresh consistent
   cold snapshot of Hermes homes, private configs/receipts, journals, Redis persistence and
   affected domain state. Preserve SQLite sidecars and filesystem ownership. Verify hashes and
   restore access before the first Olympus write.
3. Select the verified image IDs in the **existing** private Compose projects. Render and review
   the service/image diff privately. Recreate only the reviewed Benka services with explicit names
   and `--no-deps`, in dependency order. Start one gateway and its dashboard, then the matching
   workers. Keep active streams, ACLs, volume paths and other projects bound as inventoried.
4. Verify one polling owner, the running version/commit, the owner Telegram exchange, panel,
   one bounded provider call and a current sourced search. Follow the first due jobs through the
   worker to receipts and the destination topics. Review any slots crossed during downtime against
   the journal before approving individual recovery. Record the decision by the agreed deadline.

**Roll back** for a lost or cross-domain conversation, missing or duplicate polling, unconfirmed
publishing for a known due slot, duplicate delivery, or an unexplained state or permission change.
For a source outage documented at baseline, compare its scope and keep tracking it separately.

## 6. Roll back with a record of what happened

1. Stop Olympus intake and all affected writers. Preserve the post-switch state separately. Record
   the window, new Telegram updates, confirmed and uncertain sends, worker claims, appended turns
   and vault changes. Telegram messages already delivered survive a database restore.
2. Restore the **pre-switch** snapshot and matching previous images into the reviewed project
   paths. Verify hashes, UID/GID, activation receipts and dashboard attachment. Keep schedulers
   and consumers stopped while reconciling post-switch work. If the gateway must start for a
   check, first isolate its polling and dispatch.
3. Compare the two states. Carry forward verified new work and confirmed delivery identities using
   the domain recovery procedures. For conflicts or ambiguous sends, retain both copies and place
   the item in manual reconciliation. Reconcile the Telegram cursor with the messages actually
   processed. [Queue and receipt recovery](operations.md#schedules-and-queues)
4. Resume a single previous gateway and its workers. Repeat the Telegram, next-slot and panel
   checks. Record recovery duration and any outstanding items. Retain the cold snapshot and
   post-switch evidence while an item remains unresolved.

## 7. Observe, document and clean up

At the switch, after the next publishing slot, and at 24 and 48 hours, compare due jobs, worker
outcomes, receipts, pending age, reconciliation backlog, fallback frequency, restarts and disk usage
with the baseline. Verify every daily publishing class and a quiet Signals evaluation. Verify the
weekly job against a copy if it falls outside the window. Record the first natural Monday morning
when it occurs separately from the synthetic Monday run.

Record in [acceptance](acceptance.md) the operator, UTC/MSK window, source tree, both image IDs,
per-suite results, restore duration, receipt outcomes by workflow, neighbor checks, open defects
and go/rollback decision. Update [versions](../reference/versions.md), [operations](operations.md),
[testing](../testing.md) and [changelog](../../CHANGELOG.md) at the step actually reached.
Close observation after reviewing the recorded window and resolving release-blocking failures.

Remove only disposable candidate containers, networks, volumes and exports identified in this
run's inventory. Retain the active image, previous image set, snapshots and private evidence
through acceptance and the agreed rollback retention period.
