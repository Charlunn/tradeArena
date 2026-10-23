# Factory planning shape: bounded negative choice result

Base: `a499c7ba12dc704f1a4482bb5d6df5312b14b6fc`. Local virtual-data acceptance
only: no Actions, remote reruns, pushes, paid resources, PR20 edits or releases.
No production policy, risk weight, price, switching threshold or forecast model
is changed in this round. A fee approximation is not automatically a proven
plan-selection defect.

## Finding and limits

`arena/npc_production.py` compares the existing normal/avoid_peak candidates
using hourly net load divided evenly into four15minute intervals. Already issued
factory forecasts can contain a nonflat15minute rooftop shape. Nonlinear recovery
fees mean equal hourly energy alone does not guarantee equal scenario cost.

The retained finite grid covers3seeds(7/42/73),3solar-resource training presets
(.5/1/1.5),12shiftable industrial profiles and20opening coverage caps(.05..1):
2160score samples. An additional4860rounded-contract input samples use3coverage
levels(.6/.8/1),5normal/avoid forecast mixtures and3price sources(existing opening
centre/published persistence/configured cap). Prices and switching thresholds
are never tuned to obtain a reversal. Every sample is retained.

The latter grid is initially a shadow-term diagnostic, not4860executed market
transactions. Actual actor and counterparty declaration bounds admit4050 and
exclude810; excluded samples are saved separately, not counted as admissible
business coverage. Across2160opening and4050admissible matched-term samples no
choice reversal occurred. This is a finite negative result, not a proof of
universal plan optimality or equivalence for arbitrary future positions.

The largest initial-opening candidate-score difference was0.416952532yuan in
the grid. A representative admissible matched-term case also changes fees,
but retains its choice after actual24hourly virtual fills with legal rounded
quantities. The diagnostic retains full candidates, assumptions and margins.
No source change to production scoring is justified by these findings alone.

## Business acceptance

`scripts/factory_shape_acceptance.py` uses clean rooms and actual book terms,
not only scaled analytical positions. Tests compare flat and issued shapes at
the exact same rounded hourly net energy, frozen contracts/cash, published price
beliefs, risk scenarios and switching rule. Planned daily gross production is
conserved between candidates. Future actual production and private physical RNG
are blocked during selection. Full battery inventory and prior committed physics
are unchanged by scoring. Zero-PV, zero-load, flat-information and represented
customer/no-control cases are included.

Two retail-contract cases run21subjects for four calendar days across month end,
with real native NPC arrivals, quotes and matches. The first D+2factory decision
is observed at its actual issuance boundary. Both resolutions retain avoid_peak.
Each committed interval must obey physical/paired-contract cash balance,
generation/water/production bounds and storage energy/power constraints. The
storage remains idle in these particular cases; active response is not claimed.

Execution checks each of96target-day intervals: served gross equals grid energy
plus used onsitePV/heat. The daily original bill must equal cent-rounded original
interval cash; actual meter matches the bill's declared meter precision. Monthly
retail client allocations and fixed-price/cost-plus revenue and known energy
margin are independently bridged. All original audit contents and complete
NPC/queue state are included in the new-interpreter replay comparison; a same-
count NPC-content mutation must change the acceptance digest.

Published expected/risk-adjusted costs are not realized bills. Actual weather,
production noise, dispatch and later matched contracts are revealed later. The
two retail modes can alter subsequent market matches and final costs even with
the same first factory plan and physical factory meter. The report keeps the
flat-vs-shape scenario-cost difference separate from these forecast/execution
effects; it does not attribute their whole difference to hourly approximation.

## Reproduction, evidence and scope

```sh
FACTORY_SHAPE_OUTPUT=tmp/factory-shape/focused .venv/unknown-recovery/bin/python -m unittest tests.test_factory_shape_acceptance tests.test_retail_adjustments -v
.venv/unknown-recovery/bin/python -m unittest discover -s tests -v
```

All workspace `tmp/factory-shape` grid inputs/outputs, validator scripts, failed
fixture log, full executed point accounts, native orders/trades, versioned room
archives, SQLite audit originals and fresh-process digests are retained. Initial
integration failed because the old retail oracle assumed two fixed customer IDs;
it now reads the actual registered clients. The old fixture's behavior is unchanged.
This is test-helper correction, not a production-plan defect or relaxed accounting.

Final local counts, source commit, manifest, checksum and git bundle are in the
final workspace handoff. New Windows/browser/remoteCI remain unrun pending budget.
No earlier head's CI is claimed for this code. Office LAN,1350subject monthly load,
cross-runtime interchange and empirical profile/risk calibration remain unaccepted.
Historical cold outliers and the unique earlier `ERR_NO_BUFFER_SPACE` cause remain
unexplained; this round makes no overall performance-resolution claim.
