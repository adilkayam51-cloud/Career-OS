# CareerOS hybrid local scheduling — deployment and cutover

## Status and design
This development implementation provides independent public and private
supervisor queues, deterministic Asia/Kolkata slots, persistent logical task IDs,
per-worker file locks, heartbeats, missed-slot coalescing, explicit bounded retry,
and a reviewed one-way public hint event bridge. It does not deploy or activate
anything on its own. No external API for canonical Tracker Sync, Gmail receipts,
or consent is connected here. The legacy GenLead and Tracker Sync automations
must not compete with equivalent local jobs.

## Timing (IST)
PathLattice: 07:00, 11:00, 15:00, 21:00.
Tracker reconciliation requests: 08:00, 12:00, 16:00, 22:00.
GenLead: 09:00, 13:00, 17:00, 23:00.
CareerOS private review: 10:30, 14:30, 18:30.
Weekly public coverage summary: Monday 19:00.
Each installed agent ticks every 300 seconds, independently. The slot logic is
IST regardless of the Mac timezone. This is not a hard real-time guarantee.
Activation does not replay pre-install history. After sleep, only the latest
eligible slot within its grace window is created. Multiple queued old slots are
coalesced. A crash leaves the task interrupted; the explicit retry command uses
the same task/run identifier and caps attempts at two. The next scheduled slot
is independent of the failed one. Do not retry a job while a previous child
process or underlying worker lock is still active. Exit code 2 from a worker
means incomplete, not success; logs and per-worker status files retain outcomes.

PathLattice uses --respect-cadence for scheduled runs. ATS/SEC polling defaults
to four hours; issuer feeds six; BLS/GOV.UK daily; World Bank weekly. These are
initial elapsed-time polling intervals, not actual official release calendars.
Failed sources cool down one hour; access-blocked sources stay held pending
reviewed configuration change. A scheduled due-cycle can complete without
claiming full registry coverage. New configuration/registry fingerprints cause
a fresh scoped baseline. Source-specific release calendars are still pending.

## Events
The private supervisor observes valid, reviewed, unexpired public hint records
and can queue a supplemental GenLead run (maximum one observed event every four
hours, five approved source batches). Regular scheduled research has a 20-source
batch budget, not a guarantee of 50 verified contacts. Hints never add unreviewed
network targets. A new private review inbox ID set requests a private review.
Receipt reconciliation requests require an external producer; no Gmail watcher
is implemented. Tracker jobs record review-required, not completed sync.
Career review writes a count-only review report, not job packets or approvals.
Weekly public job reports coverage counts for adjacent seven-day windows, not
verified market movement or a full strategy synthesis. Public/private queues
are separate. Public supervisors do not read private ledger or inbox data.
No private data can be placed in the public event queue.

## Mac setup
Use integration/careeros-local. Follow docs/careeros-integrated-local.md and
docs/pathlattice-local.md to set up the registry, graph, reviewed source configs,
virtual environment, and latest private ledger. Keep the actual databases and
logs outside the public checkout. Before cutover, back up local state and
confirm the existing ChatGPT automation owners. Generate disabled public-only
LaunchAgents first:
```sh
cd /path/to/Career-OS
PY="$HOME/Library/Application Support/CareerOS/venv/bin/python"
OUT="$HOME/Library/Application Support/CareerOS/LaunchAgentDrafts"
"$PY" -m src.careeros_launchd --output "$OUT" --python "$PY"
```
Generation does not install or load any agents. Review the generated plist
files and their absolute paths. Create the listed supervisor log directories
before loading. Explicitly select and enable only a validated job after
confirming its current cloud counterpart is paused. For a public-only pilot,
the existing PathLattice cloud schedules are already paused at the last audit.
Do not use sudo. Inspect the Mac's local launchctl help for bootstrap,
enable/disable, kickstart and bootout. Keep separate agents for each worker.
Generate private jobs with --include-private-after-cutover ONLY after stopping
duplicate GenLead cloud execution. The generated files are disabled by default.
Tracker/career-review jobs are review requests only until the real connector
and independent approval/receipt services are integrated.

Example read-only status:
```sh
"$PY" -m src.careeros_supervisor --scope public --root "$HOME/Library/Application Support/PathLattice/Supervisor" status
"$PY" -m src.careeros_supervisor --scope private --root "$HOME/Library/Application Support/CareerOS/Supervisor" status
```
For a manual supervisor tick, use the same scope and root and replace status
with tick pathlattice (public) or tick genlead (private); GenLead requires
--local-execution and an explicit cutover to actually research. A tick outside
an eligible slot may do nothing. For an interrupted read-only task, after
checking there is no running child, use retry TASK_ID then a tick.
An external receipt reconciliation producer may enqueue an opaque event
using event receipt-reconciliation-request OPAQUE_ID in the private scope.
Never use raw email addresses, CV data, or receipt bodies as event references.

## Remaining acceptance
- Actual launchd activation, sleep/wake, reboot, lock and process cleanup on Mac.
- Independent GenLead discovery, verification and recovery workers; existing
  local research still uses interleaved conservative screening.
- Live official release calendars, broader source coverage, actual event
  producer integrations, verified employer and contact evidence.
- Incremental Gmail/Tracker Sync reconciliation with version-safe writeback.
- Real CareerOS role qualification and exact-packet approval; no automatic
  application or send path.
- Full weekly strategy, health alerts and measured yield/latency tuning.
- Explicit cloud-to-local cutover. No active automation changed by code commits.
