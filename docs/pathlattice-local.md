# PathLattice Local — public-only pilot

Status: development branch, not production. No existing automation activation or
GenLead/CareerOS integration. No paid service or account required by default.
Public source permission AND republication rights require separate review. Local
research candidates are not approved public exports. Keep state outside Git.

## Setup on Mac (manual pilot only)

1. Download/clone pathlattice/durable-local from Career-OS. Use Python 3.10+.
2. Run these from the checkout:
   ```sh
   DATA="$HOME/Library/Application Support/PathLattice"
   mkdir -p "$DATA"
   chmod 700 "$DATA"
   python3 -m venv "$DATA/venv"
   "$DATA/venv/bin/python" -m pip install 'openpyxl>=3.1,<4'
   chmod +x scripts/Start_PathLattice.command
   ```
3. Copy original PathLattice_Global_Intelligence_100_Sources_50_Parameters.xlsx
   to "$DATA/registry.xlsx", and PathLattice_Canonical_Public_Signals_v1_1_20261025.json
   to "$DATA/canonical-graph.json". Verify 100 matching source IDs/names, 20
   matching canonical names/weights, 36 graph edges; 35 legacy edges stay legacy.
4. Create "$DATA/sources.json". Start with {"sources":{},"issuer_feeds":{}} for an
   offline configuration/checkpoint smoke test. Review each provider's permission,
   source terms, usage limits, attribution and license, then populate approved
   entries. Do not commit the local configuration or SEC contact.
   The following structure is illustrative (permission confirmation omitted
   deliberately; replace with actual reviewed entries):
   ```json
   {
     "sources": {
       "S001": [{"board":"reviewed_board_token","permission_confirmed":false,"permission_basis":"review required"}],
       "S065": [{"series":"LNS14000000","signal":"P06","definition":"US civilian unemployment rate, seasonally adjusted","unit":"percent","permission_confirmed":false,"permission_basis":"review required"}],
       "S067": [{"country":"IND","indicator":"SL.UEM.TOTL.ZS","signal":"P06","unit":"percent","permission_confirmed":false,"permission_basis":"review required"}],
       "S091": [{"cik":"reviewed numeric CIK","permission_confirmed":false,"permission_basis":"review required"}],
       "S096": [{"path":"/skilled-worker-visa","permission_confirmed":false,"permission_basis":"review required"}]
     },
     "issuer_feeds": {}
   }
   ```
   Remove unreviewed entries before launching. For SEC, export a genuine
   identifying User-Agent with contact email via PATHLATTICE_SEC_USER_AGENT
   in your local terminal, never in Git. Issuer feed extensions require
   EXT-ISSUER-* ID and host/url/issuer/permission_basis/permission_confirmed.
   Verify feed rights and robots policy. Extensions are not among the 100.
5. Run `bash scripts/Start_PathLattice.command` (new cycle); resume an interrupted
   cycle with `bash scripts/Start_PathLattice.command --resume`. Use same
   registry/config to resume. New config requires a new run ID. The launcher
   uses caffeinate, a process lock and private SQLite/checkpoint files.
   Exit code 2 indicates incomplete coverage/configuration (expected for pilot).
   Inspect current-run.json, checkpoint-*.json and run.log; stop with Ctrl-C.
   Do not turn off the Mac or assume a process runs while sleeping or offline.

## Supported routes
- S001/S002/S003 employer boards, reviewed public ATS APIs:
  https://docs.greenhouse.io/job-board
  https://github.com/lever/postings-api
  https://developers.ashbyhq.com/docs/public-job-posting-api
- S063/S064/S065 BLS series interface: https://www.bls.gov/developers/api_signature.htm
  A valid series and reviewed definition/unit are required, and not every BLS
  dataset has a supported series in API v1. S064 especially requires validation.
- S067 World Bank indicators: https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures
  Paginated responses rejected, not silently truncated. Release date unknown
  where not supplied. No release cadence engine yet.
- S091 EDGAR submissions: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
  Form D/D-A is an offering notice, not proof of completed funding or hiring.
  Filings metadata only, not full-text classification. Recent filings only.
- S096 GOV.UK public content: https://content-api.publishing.service.gov.uk/
  Guidance hash/version, not legal effective date or visa eligibility.
- Optional reviewed issuer RSS/Atom: funding-related headlines are review
  candidates, not independently verified funding announcements.

## Gates and remaining work
This is not a deployed 100-source research platform. No source counts as
integrated merely because an adapter exists. Require live endpoint evidence,
reviewed source permissions, license and scope, valid observations, no duplicates,
stable checkpoints and macOS execution readback. No graph causal inference or
weighted index from incomplete coverage. Cross-provider entity resolution,
full filing/release analysis, broader labour statistics/regulatory coverage,
skill/pay/work-mode normalization, true vacancy lifecycle, 7/30-day trends,
due-source cadence and scheduling, independent parallel acquisition, verified
append-only workbook synchronization, weekly aggregation and monitored
production run remain pending. Do not write to original design workbook without
version-safe merge/readback. No GenLead trigger or private data consumption.
