# Replicated frontend engineering acceptance

Baseline: 1ac842b, 2026-10-12. Existing own-cloud Edge and isolated synthetic 1350-subject room, plus preserved old rooms. Personal execution, no external coding task. Do not navigate production exchange or change its design.

## Bounded coverage
- Navigation: all retained menu pages, refresh/back/forward, unsupported hash
- Queries: empty/invalid/reversed/out-of-range dates, recovery, 96/24 conversion, no hidden or future data masquerading as known
- Trading: read-only closed window, valid/invalid inputs, quick dialog close/reopen, draft preservation, repeated submit/cancel, export/import template
- Settlement/profile: own actor values, temporary/final labels, all exposed file routes and actual file contents
- Resilience: temporary connection loss/recovery, public chart fetch failure retry, logout/back isolation
- Presentation: desktop and narrow viewport overflow, modal and download controls reachable, console errors
- Performance: measure loading/request timing and browser CPU/heap/DOM stability during polling/navigation; record local scope and samples, not production scale claims

## Exit rule
Fix and retest observed blocking/major defects. Final report distinguishes measured pass, failure and unexecuted items. Preserve evidence and existing data. No merge/release implied.

Round closed with scoped findings and release-gate limitations in RESULT.md. No production qualification or release is asserted.
