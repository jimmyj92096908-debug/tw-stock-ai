# 2026-12-01 local research checkpoint

## Owner evidence
- c3c5a4d: 41/41 local unit/regression tests pass.
- MOPS t108sb27 owner export CP950, 986 CSV records (not 985 data rows; repeated header encountered), SHA256 ff899847b2f0087abd33f0e4d2ba4974989c57e9aa9b8635ed9d12ee460433b2.
- Full replay stopped on repeated header. Preserve original file, no approval.
- Earlier 8bb78f6 binding: 3 issuer candidates, two match, 3416 conflict, 12/57 paths counted, no approved witnesses. 0765d84 agent probe yielded zero candidates.
- Frozen research feature rows 1005064; 2533 TWSE missing explicit cash target events. Previous 12 research Ridge fits do not establish deployable performance.

## Fix in this commit
Skip only identical 19-column headers, retain original CSV record numbers and report header positions. Changed header-like rows fail closed. Event duplicates remain unresolved even across page headers. Two extra tests; local execution pending. No changes to raw export, production Neon, LINE, main branch, schedules or credentials.

## Resume order
1. Run updated regression tests (43 expected) and replay pinned CSV using new isolated worktree; output private JSON. Confirm original hash and count; review candidate and unresolved rows.
2. Export full frozen target roster via offline audit, validate digest; extend exact stock/date join across official annual exports. Do not assume current export covers other years or markets. Validate announcement revisions, explicit amounts, date semantics, corporate action completeness and entitlement before approving labels.
3. Finish training/validation and prospective holdout, transaction costs, benchmark and risk metrics. No live predictions until gates pass.
4. Build private APP/PWA and LINE shared-core interfaces, mock-only while model blocked; full security/integration tests before deployment. No changes to existing LINE without separately controlled integration. Preserve zero additional cost, exclude delisted stocks and 1589.
No work is implied to run unattended; this checkpoint is a handover, not a release.
