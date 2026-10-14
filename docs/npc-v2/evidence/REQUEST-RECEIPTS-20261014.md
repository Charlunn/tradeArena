# Durable trading receipts, 2026-10-14

Source: local cc4e3f2, remote 0a64cb83fb3e10ed0478f8b3a5353bf2aaa7e685 (all six changed blobs independently read back and matched). Expanded tests: local 11fcd77, remote d9df5945b90d5254765e1a387156b1f63a6d1064.

Eight focused checks passed in 6.710 seconds: world submission retry before stale revision and after restart, conflicting identity rejection, persistence failure isolation, actor isolation/deep-copy lookup, non-mutating receipt status, original terminal batch/cancellation replay, concurrent identical requests, finished-cache receipt reconstruction from authoritative commands.

Requests carry a client-created ID. The economic mutation and its receipt are saved in the same private candidate before publication. Reusing the same ID with another economic intent is rejected. A successful retry returns the original receipt without charging again. Authentication and actor scoping precede lookup. Missing receipts do not prove non-execution. This is not a guarantee against someone intentionally making a second request with a new ID.

The original terminal and enterprise client persist IDs with unknown-result state and can resolve it through a read-only, actor-scoped status action. IDs use getRandomValues rather than secure-context-only randomUUID because internal installations can use LAN HTTP. Frontend syntax checks passed; browser acceptance of this new receipt UI is in progress, not complete.

Previous arrival browser verification used source 4d1cf38 / remote 150eacb2615b2ba320a95a5224804ee538872f3f, fingerprint a7aca92bee58c340a27d342213617ff278328728acf1321527fcd4fea2e4d831. In the cloud Chrome UI an organizer started a 1350-subject room, a member submitted and cancelled one order, selected D+3 and observed clock advancement without refresh. Its command archive replayed in 11.563 seconds with the same cancelled member order and exactly two charged actions. See arrival-browser-replay-20261014.json. This earlier browser result does not validate newer receipt code.

Neither this note nor the focused checks constitute full NPC market acceptance, merge approval or a release.

## Subsequent visible browser validation

The same receipt runtime (fingerprint 23d2a4ed098f221c79231560ba4ae2703ea66c88e6411edc4f2b04be06d92a50) completed normal submit/cancel through cloud Chrome; both durable receipts replayed with exactly two actions in 12.265 seconds. A separate fresh 1350-subject room used an isolated test-only server wrapper to close one order connection after economic commit but before JSON delivery. No production code or security settings were changed for fault injection. The actual browser showed an unknown response and disabled confirmation; attempting a new declaration opened the pending-result dialog. Clicking its refresh/check action returned the original order #4294 and cleared the pending state without resubmitting. The saved archive contained exactly one member submit and one receipt, with one charged action. Fresh replay passed in 11.138 seconds, preserving the open order and unchanged archive. Both services were stopped normally.

Evidence: receipt-browser-replay-20261014.json and receipt-lost-response-replay-20261014.json. Screenshot SHA256 is recorded separately after capture. These are bounded browser cases, not full-month or all-role acceptance.

Captured cloud-browser recovery screenshot SHA256: ecb9d63ad81b36cd08da5b90df74c056e3e2891d579d5ffd58bb72b25d71d69b.
