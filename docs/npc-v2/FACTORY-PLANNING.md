# Bounded own-factory planning candidate

2026-10-14 06:03UTC. Opt-in, incomplete product acceptance. Root implementation; independent read-only review.

## Scope

Set physical_options.npc_production_plans=true in an enterprise-reconstruction-v1 arrival room. Before its D+2 declaration, an NPC directly owning an industrial factory may choose normal or the existing avoid_peak candidate. Human-controlled factories, ordinary retailers and VPP customers are not controlled by this policy. Existing explicit normal/catch_up/human plans remain authoritative. Existing working orders cause a recorded skip rather than a change to their physical exposure. This can exclude factories that previously placed far-date orders; it is a deliberate partial-coverage limit, not comprehensive production optimization.

Only existing candidate schedules are compared. avoid_peak still uses the model's fixed teaching signal to position its flexible block; this does not optimize arbitrary start hours. Fixed process load and scheduled gross daily energy remain unchanged. Different self-generation utilization may reduce net purchased energy. Actual output still depends on interval noise and service availability; identical actual day output is not promised.

## Information and economics

Initial contracts are frozen before any plan change. Both candidates use the same24 already-published hourly persistence references, actor-private contract positions/cash and three explicitly synthetic price/load scenarios. Existing point settlement/recovery formulas calculate96 point costs. Daily costs are summed before expected cost and upper-tail CVaR, using the same actor risk aversion as trading. A1yuan or0.1% materiality threshold avoids a switch on negligible estimated gains. Recovery reference remains a bounded estimate; future realized prices/weather/production and other actors' private data are never consulted.

Normal can win despite lower midday prices if its risk-adjusted contract position is better. A planned order is not counted as a fill. Working orders conservatively block this bounded production step.

## Persistence

The automatic helper calls ProductionModel.set_plan without appending a manual production_plan command. The parent deterministic arrival/tick command reconstructs it. model.plans provides a once-per-delivery-day marker, including a chosen normal plan. Actor-local production_assessments retains the published reference, candidate costs, chosen mode or skip reason. Existing finished checkpoint model/state serialization includes these fields. No history or original contract book is rewritten.

## Verified evidence

Runtime fingerprint cb6ba213ac1ff4f2d425d78ebe66b6df3212ab57e6493e8c03a371e1fd0ad97d. Four focused tests passed2.960s; combined26 shared-physical, quantity-scale, arrival, receipt and production checks passed17.058s. Coverage includes both chosen modes, refusal to read future actual production, fixed/gross plan preservation, human/client boundaries, working-order skips, no duplicate manual commands and exact archive replay.

Actual synthetic four-day run:1350 subjects,384 physical points,quantity multiplier30,6299orders,3469trades.41 factory decisions chose avoid_peak;31 retained normal after scoring and36 had no movable block. Run/save44.646s. Authoritative replay48.157s matched all market events, NPC states, production plans and two actor statement totals exactly; original archive checksum remained unchanged. This is an engine run and replay, not four days of browser testing or calibrated real-market evidence. Exact result and reproduction script are preserved.

Final full-month/new-version browser acceptance, coordinated re-planning of existing working orders, multi-day/retailer demand-response agreements, and empirical price/capacity calibration remain open. No merge or release.
