# Private LINE report safety candidate

Branch only; not deployed, no real messages sent. Existing production webhook is untouched.

- The CLI now requires LINE_REPORT_OWNER_USER_ID in a protected environment and only uses that single existing recipient. Never paste the value in chat or commit it.
- Uses official quota and consumption GET endpoints; blocks unknown/unlimited/over-200 limits and leaves 20 messages in reserve. This is a conservative application cap, not proof of the account subscription or a guarantee against other senders.
- Uses a bounded in-process retry with the same UUID and payload. No redirects; 429, auth failures and unproven conflicts stop. 409 with an accepted request ID is accepted, not delivered.
- A process crash or rerun after an uncertain response is still a gap. Do not rerun blindly; reconcile first. Durable outbox, cross-process idempotency and live quota validation remain necessary.
- The existing send_report function keeps its legacy default for compatibility; the CLI uses private mode. Do not use the legacy default for new live paths.
- Existing main branch daily workflow is unchanged. Before any merge or activation, set the owner secret through GitHub Settings and wire it to the workflow, verify the actual free plan, run dry-run and isolated mocked tests, then approve a real single-recipient test. No model predictions until release gates pass.
- No automatic trade, production database migrations, paid upgrades or webhook cutover.

Official API references: https://developers.line.biz/en/docs/messaging-api/retrying-api-request/ and https://developers.line.biz/en/reference/messaging-api/
