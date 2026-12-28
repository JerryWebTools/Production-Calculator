# Production Calculator — v2.7 Release 1 candidate

## Scope and release history
- Official PRODUCTION v2.6 Release 1 deployed source: `1df229eb4bf23f8e6e828b2b12412dba61755ee3`; Pages deployment run 46082665044.
- Source for approved Phase 1 and Phase 2 workflows: TEST Build 73 merge `34f4b1f7ff9ee16708bb404cc6d9cca3e6d9078e` (PR #35), checkpoint `7a0ec48c9283492a9f57d630446c69bdb2d212f6`. TEST PR and post-merge CI passed, Pages run 52231447396 succeeded.
- Native iPhone evidence supplied for TEST Build 73: release screen, retained folders/tags/notes, new-note keyboard opens, existing note opens without keyboard, compact timestamps and stronger text color. User reported Pass. This does not replace native verification of the official production upgrade.
- User selected v2.7 Release 1 for PRODUCTION; preparation only. No merge, publication, production-main change, TEST change or Phase 3/4 work authorized here.

## Candidate contract
- Channel: PRODUCTION; `v2.7-release-1`; cache `production-calculator-v27-release-1`.
- Official name, URL, scope, QR and icons preserved. Removed TEST banners and visible release labels; corrected the prior production manifest's stale TEST description. English and Spanish release notes.
- The official v2.6 updater parses release identifiers, so the candidate uses that same compatible format and updater logic. No manual reinstall or storage clearing.
- The approved TEST application code is promoted with only channel/release changes. Candidate cache activation deletes old official release caches only, not TEST caches. Same-host Pages paths do not guarantee isolation of localStorage; do not transfer or clear user data.
- Existing storage keys remain unchanged. Legacy Quick Seed tare is interpreted as KG where stored without explicit unit metadata by approved Build 73 migration logic.

## Verification gate — NOT READY for release
- Local JavaScript syntax and all six Node test suites passed (Bulk mathematical/app integration, Line 1, Quick Seed, production lines, timing).
- Python tests compile. Added official v2.6 -> v2.7 browser upgrade: generate real legacy saved orders, Quick Seed draft/order, calculator history; verify saved settings/preferences/brain records, update banner, release identity, replacement cache, untouched TEST cache, offline reopening and legacy input restoration in both languages.
- Local Chromium launch failed because /usr/bin/chromium points to a missing executable. No browser-level assertions ran. Hosted CI run 52234586431 passed syntax, all calculation/timing suites, 28 rendered disclosure profiles, Phase 1 (en/es), all 12 Phase 2 Quick Notes profiles, and 20 equivalent calculator workflows. Only the new official upgrade check failed: while preparing the old v2.6 baseline, the stored Quick Seed draft quantity did not match the intended replacement value "4". No update had occurred. The corrected test focuses the old editor, replaces the existing quantity using actual keyboard input, asserts the UI value and awaits persisted draft data before leaving the old calculator. Original data-preservation assertions remain intact. Awaiting a new hosted run; production upgrade/offline and native iPhone verification remain pending.
- PRODUCTION release requires successful hosted full checks, explicit user authorization before merging/deploying, deployment verification, and native iPhone smoke checks. The exact deployed production baseline must remain available.

## Rollback plan (not executed)
Preserve the exact previously deployed commit. If a rollback is needed, prepare a separately reviewed higher-ranked official release (e.g. v2.7 Release 2) based on the prior working application, verify its updater and data compatibility against the newer release, then deploy only with explicit approval. Do not clear storage, reset user data, or assume the old code understands notes/fields introduced by this release. Test preservation/recovery before rollback; a simple version-number downgrade will not trigger the installed updater. This plan has not been tested.
