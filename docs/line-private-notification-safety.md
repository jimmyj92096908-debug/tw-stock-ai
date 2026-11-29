# Private LINE report safety candidate

Branch only; not deployed, no real messages sent. Existing production webhook is untouched.

- The CLI now requires LINE_REPORT_OWNER_USER_ID in a protected environment and only uses that single existing recipient. Never paste the value in chat or commit it.
- Uses official quota and consumption GET endpoints; blocks unknown/unlimited/over-200 limits and leaves 20 messages in reserve. This is a conservative application cap, not proof of the account subscription or a guarantee against other senders.
- Uses a bounded in-process retry with the same UUID and payload. No redirects; 429, auth failures and unproven conflicts stop. 409 with an accepted request ID is accepted, not delivered.
- New proposed outbox stores event key, exact payload SHA-256, UUID, state and reserved attempts before API calls. Same UUID on restart within 23 hours; changed payload, expired key, three reservations or definitive rejection block until manual reconciliation. Session advisory lock requires a direct PostgreSQL connection (not transaction pool). No production schema applied; legacy sender must not run concurrently during future migration. Acceptance is not proof of handset delivery. Retain outbox rows to prevent replay.
- The existing send_report function keeps its legacy default for compatibility; the CLI uses private mode. Do not use the legacy default for new live paths.
- Existing main branch daily workflow is unchanged. Before any merge or activation, set the owner secret through GitHub Settings and wire it to the workflow, verify the actual free plan, run dry-run and isolated mocked tests, then approve a real single-recipient test. No model predictions until release gates pass.
- No automatic trade, production database migrations, paid upgrades or webhook cutover.

Official API references: https://developers.line.biz/en/docs/messaging-api/retrying-api-request/ and https://developers.line.biz/en/reference/messaging-api/

- Daily CLI additionally obtains three independent top-3 score rankings using matching stored trading dates and the official active issuer allowlist. These are existing heuristic scores, not model predictions. Excludes 1589 and 1808. CI uses only disposable localhost PostgreSQL and mocked LINE API; production schema and secrets remain untouched.

- Market breadth reports stored stock price changes, not index returns or regime forecasts. Exact Chinese commands use current issuer receipts (14 days); no live predictions. The candidate reader needs separate permission verification for both issuer receipt tables. No grants or deployment applied.

- Private UI requires LINE_PRIVATE_UI_ENABLED=true and exact LINE_REPORT_OWNER_USER_ID. Default plain text remains unchanged. Owner receives quick replies for existing stock commands, and a Flex menu plus the original text for help. Rich Menu JSON and SVG are offline draft assets only; PNG conversion, official API validation, owner-only assignment, and rollback of the previous menu remain deployment gates. No menu creation, upload, link or webhook switch was performed.

- Private portfolio foundation: absolute holdings snapshots (not transactions), cash, exact scaled integer cost/valuation, missing-quote blocks, concentration observation, event replay protection and owner-scoped storage. Reserved portfolio commands are not forwarded or stored in general LINE text logs by the candidate. Disabled/non-owner requests are consumed without a reply. The real candidate entry deliberately has NO portfolio adapter wired; production activation needs dedicated role/grants, official eligibility/dated quote adapter, backup and owner consent. SQL is tested only on disposable localhost. No realized P&L, dividends, tax, execution or actual alerts yet. Do not enter holdings in the currently installed legacy webhook.
