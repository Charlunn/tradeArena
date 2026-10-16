# Mixed generation: implementation checkpoint

Status: foundation only; no selectable mixed company and no new release.

## Chosen representation
A company owns existing independent generation market units. Unit IDs remain the keys for physical meters, contracts, nodal prices, reference-price groups and settlement. Company results sum the separately calculated unit results; they must not net deviations before recovery. A company ownership record never adds another generator or doubles province capacity.

The first foundation validates explicit disjoint ownership against authoritative physical assets. Composition is reported as installed MW proportions, not energy shares. Existing assets, generator states, opening contracts and NPC assignment remain unchanged when an ownership record is supplied. This is synthetic training configuration, not a declaration that all real enterprises use this registration arrangement.

## Remaining integration
- Persist company ownership through room options and reconstruct it before replay (foundation wired; round-trip verification pending).
- Assign all component seats atomically to one account. Do not give the same room token to several seats: current authenticate returns the first match.
- Add explicit active-unit selection with server-side membership checks across management, room APIs, world APIs, stream authorization and decision replay. Do not trust a client-supplied seat ID.
- One company claim removes every owned unit from NPC control. NPC companies otherwise keep independently calculated unit actions initially; joint company optimization is a separate unimplemented behavior.
- Keep declaration counters and gross limits per existing registered market unit in this first representation. Display this scope explicitly, and do not advertise one company-wide quota. Company-wide quotas would need a separately versioned rule and replay key.
- Member chooses company type and size; show the composition and available units after assignment. No list of hundreds of interchangeable names.
- Company-level statements sum unit statements and preserve unit-level details. Never apply one hydro exemption or one blended reference-price class to the whole company.

## Checked locally
- Registry rejects duplicate company IDs, duplicate units and multi-company ownership.
- A 30 MW solar / 70 MW thermal example reports 30% / 70% installed capacity.
- Immutable registry supports room candidate deepcopy.
- Full default roster with a solar/wind/thermal company retains identical physical assets, initial generator states and opening contract quantities compared with the same seed without ownership metadata.

These are focused foundation checks, not a browser or economic acceptance pass. PR16 selection changes remain a separate pending merge.
