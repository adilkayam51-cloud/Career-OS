# CareerOS / GenLead / PathLattice local integration (development only)

## Boundaries and ownership
- PathLattice: public market data only. Registry: 100 candidate sources, 50 parameters, 20 weighted canonical signals, 36 canonical edges. Existing public-only CLI, source health and checkpoint JSON remain independent. No private data backflow.
- Public Intelligence Gateway: one-way reviewed, expiry-gated hint envelope. Only fixed allowlisted fields leave the checkpoint. Source URL, employer domain, action, dates and canonical IDs are checked; no narrative payload, private files, candidate IDs, CV, contact emails, application state or Gmail. Integrity hash detects accidental edits; not a digital signature or proof of public licensing. Treat checkpoint and review manifest as trusted local inputs; never publish them wholesale. An independent review of the exact evidence and reuse permission is mandatory. No automatic public sharing. No hints is a valid state.
- GenLead: email-first research on reviewed employer-controlled URLs. Reads public hints optionally, prioritizes matched employer domains and alternates independent exploration and geo/remote lanes. No new network target comes from public hints. Negative hints affect order, not a hard suppression decision. Every approved source is retained. Existing private suppression holds take precedence. Public event does not establish vacancy or eligibility.
- CareerOS Tracker Sync: remains the only canonical tracker reconciliation owner. The local adapter reads V14 Suppression, Sent Evidence, Active Conversations and blocked states in Opportunity Pipeline; conservative domain/alias/email holds. Absence is not clearance. Workbook hash does not establish latest Library version or completeness. No writeback, Gmail action, or watermark advancement here. Historical archive, aliases/parents, 45-day history and freshness require independent reconciliation.
- CareerOS private review inbox: idempotent private staging of pending/verified GenLead contact evidence; not READY EMAIL, READY ATS or an application packet. The existing src/core.py and src/main.py guarded job eligibility and authorization, packet hash consent, attempt/unknown tracking, receipt attestation and scorecard remain authoritative. No integration path calls those mutation endpoints automatically. No fabricated job IDs, consent, CV transfer, drafts, emails or applications.
- Separate local SQLite files and process locks; no shared public/private database. The repo is public: do not commit local manifests, contact evidence, ledger, CV, logs, auth keys or live DB. Zero additional spending; no paid providers, deployments, subscriptions or overages.

## Local pilot instructions
Use branch integration/careeros-local. Python 3.10+ and openpyxl are required.
Run from checkout:
```sh
CO="$HOME/Library/Application Support/CareerOS"
mkdir -p "$CO"
chmod 700 "$CO"
python3 -m venv "$CO/venv"
"$CO/venv/bin/python" -m pip install 'openpyxl>=3.1,<4'
chmod +x scripts/Start_CareerOS.command
```
Follow docs/pathlattice-local.md for reviewed public configuration and original registry/graph copies. Put a CURRENT private copy of the canonical V14 ledger into CareerOS/CareerOS_V14_Live_Ledger.xlsx under Application Support. GenLead/sources.json is a private list of reviewed entries containing employer domain, HTTPS career page on that exact domain or its subdomain, geo/remote lane, role, access_permitted=true and documented permission_basis; optional employer_alias. Start with an empty list; never mark permission confirmed without review. This is a bounded pilot, not dynamic internet-wide discovery.
```sh
bash scripts/Start_CareerOS.command pathlattice --run-id pilot-public-01
bash scripts/Start_CareerOS.command publish pilot-public-01
bash scripts/Start_CareerOS.command research pilot-private-01 --budget 20
```
Before publish, place a local PathLattice/public-reviews.json list (empty list [] allowed). Each row has observation_id, exact source_url, reviewed_at (timezone), expires_at, employer_domain (or null), action (research/recheck/deprioritize), public_evidence_reviewed=true and reuse_permission_reviewed=true only after actual review. Invalid/expired cues are rejected or omitted. Query-bearing URLs are refused rather than leaking tokens. Funding/filing event freshness is based on event time; vacancy snapshots on observation time. Research still runs if hints are missing or invalid. A run ID resumes the same approved manifest; a changed manifest requires a new run ID. An incomplete run exits 2. Review the saved report and separate private inbox, do not interpret pending counts as verified. The local pilot has no automatic sending/submitting ability.

## Scheduling and remaining acceptance
Existing GenLead schedule 09/13/17/23 IST and Tracker Sync 08/12/16/22 IST remain active. PathLattice daily 07/11/15/21 and weekly Monday 19 IST remain paused. Do not enable another scheduler that duplicates active work. Before migration, validate launchd, source cadences, heartbeat and conflict recovery, then explicitly agree a scheduler cutover. Never let the public engine depend on personal execution or the private engine depend on public feed availability.
Remaining: live permission-reviewed data acquisition (prior DNS failures), public evidence reviewer and source coverage, automatic source expansion with bounded budgets, independent discovery/verification workers, trustworthy complete current historical suppression reconciliation, entity/alias resolver and actual verified email qualification, validated private packet formation and exact authorization, version-safe canonical workbook merge/readback, authenticated receipt integration, comparative yield metrics, monitoring and user-approved scheduling. Existing gateway is staging, not production. No production merge/deployment or schedule modification from this branch.


## Live connectivity and durable public acceptance import
The network restriction in ChatGPT is not changed. A bounded standard GitHub
Actions connectivity test (not a production crawler or recurring schedule)
accesses BLS, World Bank and GOV.UK with their documented official APIs.
Its optional official-acceptance.json artifact is retained for seven days.
Download only from the known repository's successful acceptance workflow,
check the run ID and source health, unzip locally, then:
```sh
bash scripts/Start_CareerOS.command import-public-test /path/to/official-acceptance.json
```
This imports into local PathLattice state.sqlite with original observation
timestamps, fixed source scope, content hash validation and stable import run
ID; duplicates are idempotent. The checkpoint records zero local network
attempts and explicitly identifies the acquisition origin. The checksum is not
a signature; do not accept files from untrusted parties. Imported test baselines
are segregated from ordinary live-run comparisons by registry fingerprint.
Historical observations are not new market events. The normal publish command
still requires evidence and reuse review; unknown release dates and stale
events are not eligible for actionable hints. No automatic employer targeting,
private data or applications are created. Actual local Mac connectivity still
requires execution of the normal pathlattice stage with reviewed sources.
