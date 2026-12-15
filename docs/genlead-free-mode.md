# GenLead zero-additional-cost mode

Personal, local-first execution. No new paid API, cloud compute subscription, or
automatic billing. Existing internet, hardware and electricity are excluded.

## Runtime policy
- Run the worker on an existing user-controlled computer, independent of chat.
- SQLite is the default persistent store; optional Neon only after confirming free plan and available quota.
- GitHub Actions is for software tests, not an unrestricted hosted research worker.
- Optional Vercel Hobby dashboard only within personal-use limits.
- Keep private inputs, lead records, credentials and logs outside the public repository.
- Only read employer-authorized public recruitment sources and documented feeds where terms permit this use.
- Respect robots rules, access restrictions, and retry-after; no CAPTCHA or login bypass.
- Do not call paid or metered search/LLM providers by default. Stop on unknown cost.
- Optional free-tier search requires an independently enforced zero-spend cap.
- No guessed contacts, application submissions, CV transfers or email sends.
- A vacancy alone is not an email lead.
- Unknown suppression, hiring eligibility, or evidence means pending, not verified.
- Target: 25 geographic and 25 India-eligible remote verified contacts, not a guaranteed yield.
- Record explicit incomplete reasons for source exhaustion, unavailable computer, deadline, or quota.
- Keep PathLattice and Tracker Sync independent and unchanged.

## Deployment gate
Local runtime must be installed and started on the user's device before a chat-independent
run is possible. The computer must stay awake and online. No claims of an active worker
until a persistent run ID, batch records and heartbeat are observed.
