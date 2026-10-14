# Bounded arrival-month verification

Run from repository root with PYTHONPATH=. using the exact source version of the archive. These are isolated synthetic kernel measurements; they do not substitute for visible browser acceptance or establish real-world calibration.

- `python scripts/npc_recovery/run_arrival_month.py`: 1350-subject October31-day run, daily save, optional finished cache and in-process verification. Refuses an existing primary archive rather than overwriting it.
- `python scripts/npc_recovery/verify_arrival_month.py replay`: new-process authoritative command replay, exact events/NPC state and two statements, unchanged original archive, then optional cache generation. Copies the authoritative archive to a cache-free isolated directory and never removes the original.
- `python scripts/npc_recovery/verify_arrival_month.py cached`: new-process cache restore and exact comparisons plus market-distribution diagnostics. Requires a completed cache.

Output: output/npc-recovery/arrival-full-month-final. To start a new experiment use a new isolated directory consistently in both scripts. Keep source archive, fingerprints and logs with each run. A partial or interrupted cache remains optional and cannot establish a pass. Large run metrics describe this host, not a promise for every personal computer.
