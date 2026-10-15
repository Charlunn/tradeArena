# First internal version release gate

Target: small internal, virtual-funds training pilot on a controlled LAN. This is not a public production exchange or a claim of full physical-model fidelity.

Frontend acceptance is one release gate, not an automatic publish action. The final candidate must have:
- Core room/member, order, fill/cancel, advancement, settlement and review flows working through actual UI.
- Account/room boundaries enforced; no duplicate business effects after repeated clicks; clear uncertain-result handling.
- Reference UI preserved, supported menus only, current-room profile and usable Office exports.
- Reproducible start, stopped consistent data backup, independent restore and a paired-code/data rollback procedure.
- Explicit known limitations, intended internal scale and operator instructions.

This round verifies own-cloud Linux Edge. It does not certify Safari/Firefox, the eventual Windows host, LAN latency/throughput or production load. A target-host smoke check and internal pilot size are required before final release approval. No merge, tag, GitHub release or deployment has been performed by this acceptance round.

Operations: one process per data directory. Stop the service before a filesystem backup; preserve the entire data directory, including management and decision database, alongside the exact source revision. These files include account material: store privately, never in Git. Restore into a new directory and use the corresponding source revision; do not overwrite originals or bypass engine fingerprint checks. Roll back both matched code and data, not just static files if engine code changed.
