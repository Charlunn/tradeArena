# Final cross-month forecast boundary check

2026-10-14 23:28–23:32 UTC. Runtime a44985e41ec3f949ae2535e9698e49e977bf0189d4001ee3b11b65e111de4103.

Independent read-only review reproduced a supported October28–November29 room
whose final-day projection requested3128points at current step40. The forecast
engine limit is3072; previously this raised and failed the entire public/enterprise
view. Root fixed the helper to return an explicit beyond_forecast_horizon empty
projection; it does not increase the physical simulator limit or fabricate weather.
Near-date projections and other enterprise/public information remain available.

Root passed19 focused checks (public beliefs, world views, production, amendments)
and JavaScript syntax validation. Independent review passed14 focused checks and
verified public/enterprise snapshots for the far date,24 own hourly enterprise rows,
96 near-date forecast points, unchanged economic state, and no future-actual call.

Actual own-cloud Chrome at500CSSpx:
- Created a new isolated virtual administrator and1350-entity October28–November29
  room through management UI, enterprise NPC mode, manual clock, base physical scale
- Initial start with no member was rejected as required; no duplicate successful start
- Created and assigned one synthetic hydro member, then started successfully at40/3168
- Navigated through World Management to public information; selected November29
  in the visible date input: explicit forecast-gap wording, weather/current prices
  still present, no page failure
- Selected October30: hourly wind/solar forecast returned, issuance40 unchanged
- far-date.jpg is an unmodified native browser JPEG capture

Synthetic room a75a02d7458d is paused/manual, not production. No automatic cross-month advance or full-month browser acceptance is claimed by
this boundary check. The member order flow below was subsequently verified.
The exact-fingerprint whole-month run/replay completed separately at 23:53 UTC.

## Final-runtime member order flow, 23:43–23:47 UTC

The same isolated manual-clock room was restored after the local server restart.
A separate synthetic member session logged in and used the visible fusion order
book at 400 CSS px (ordinary resized/zoomed desktop Chrome, not mobile-device
emulation). For October30 12:00, the member selected SELL, entered10 MWh and
284 yuan/MWh, and confirmed once. Order#1 appeared with10 MWh pending;
remaining actions changed700→699 and available sell quantity29.716→19.716 MWh.
The member opened the visible quick-cancel dialog, checked that exact order,
and confirmed once. After the asynchronous pending state, the book showed no
pending sell quantity, available29.716 MWh and698 remaining actions.
member-cancel.jpg is the unmodified JPEG screenshot after the verified result.
No duplicate submission or cancellation was used. This is a bounded actual UI
order/cancel check on the final runtime, not a full-month browser run or evidence
of autonomous advancement in this manual-clock fixture. The earlier timed-room
check remains explicitly pinned to its prior849565 runtime.
