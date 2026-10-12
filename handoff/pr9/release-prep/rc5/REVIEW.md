# rc.5 scoped review — 2026-10-12

User approved a small office-display update, heatmaps, professional audit, simulation/UI checks and next portable prerelease. NPC strategy changes remain deferred.

## Implemented
- Authenticated read-only `/api/display`, positive public whitelist. No private portfolios, orders, planned offers or future trajectories.
- Month × 96 heatmaps: realized RT only, day-ahead whole-day vintage on day entry. Forecast static DC dispatch replaces query-time synthetic sine series, uses boundary-known state. No full UC/ramping/storage optimization claim.
- Day-ahead values frozen, persisted and replay-checked. Exact rc.4 engine fingerprint accepted for additive migration. Missing old vintages remain blank on repeated save/reload; not backfilled.
- Fullscreen, month selector, common scale, pointer/keyboard cell reading, polling without overlap, offline stale warning, explicit timezone, no-volume label and outside-scope texture.

## Completed evidence
- simulation.log: synthetic full default roster, no pre-start leak, initial RT40/DA96, frozen same-day vintage, cross-month95→136, future blanks, changed supply changes clearing, dispatch balance/lines, positive whitelist, restart and old missing-vintage preservation.
- http-lifecycle.log: authenticated create/start/public projections/member permissions/logout/restart, two cycles.
- room-regressions.log: three existing room-configuration tests.
- Independent fairness review found no blocking issue; it noted committed-step semantics and legacy missing-vintage limits.
- Independent visual review examined actual own Linux Edge screenshots. Initial UI6/UX6.5 exposed date compression, repaired. Fullscreen1364×1024 UI8/UX8, no crop or overlapping date labels. Actual office viewing distance and complete accessibility are not verified.
- Native own Edge UI bootstrapped admin, created room, assigned participant and started, opened display; confirmed full-screen, arrow-key movement, published values, same-day future RT blank while DA published, future-day both blank. Screenshot evidence stays in isolated local synthetic fixture.

## Release gates
Windows extracted-package workflow must pass before creating rc.5. No assertion of target-PC LAN capacity or entire market-strategy acceptance. Existing limitations remain in release/NOTES.md.
