# Frozen current-runtime month archive

Synthetic training room frontmonth01, runtime ecdf80442dfa352b893b3a1d8c9fd4c66cb1b24fb8396d1250bbbc0d8d77fa01.

Decompress frontier-month-20261015.json.gz as frontmonth01.json into a new isolated output directory. JSON SHA256: 96419e7581bc51ec9672c286e82a7fc8605066400248d4fd3cd17e00bd0f454e. Gzip SHA256: 28496e9455be3f0e2e6699dd668ebe6eac04430ab5ff09f5d42620a98db5d658. Gzip is deterministic (mtime=0), 88,600 bytes. This is a command archive, not an expanded in-memory world; reconstruction needs the exact runtime.

Copy frontier-month-run-20261015.json to result.json in the same directory. Run from repository root with PYTHONPATH=. python3 scripts/npc_recovery/check_solar_enterprise_month.py replay --output <isolated-directory> --room-id frontmonth01. Replay must compare exact event/state/plan hashes and statements. It passed in the independent process on 2026-10-15; see frontier-month-replay-20261015.json.
