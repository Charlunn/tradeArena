# Managed enterprise-policy entry (2026-10-14)

The management UI previously offered only the legacy NPC toggle. The reconstructed enterprise controller could be created programmatically, but a normal organizer could not select it. This gap prevented treating backend benchmarks as product usability evidence.

The existing NPC selector now offers baseline, enterprise-plan experiment, and no-NPC modes. A separate explicit synthetic quantity selector offers 1x or 30x. Defaults remain baseline/1x pending acceptance. Enterprise mode maps on the server to the existing enterprise policy, independent arrivals and bounded own-factory plans; it does not accept arbitrary runtime flags. Disabled NPC plus enterprise mode is rejected. Scale is validated as numeric 1 or30, excluding booleans. It scales physical quantities through the existing common mechanism, not price limits. Management status reports the selected mode and scale.

Verified through own-cloud Chrome on the current candidate: disposable organizer created an October1–31 room through the form, selected enterprise/30x, created a virtual member, assigned the visible cement-company seat, started the room and advanced once. The UI reported 1,350 subjects and10:15; no manual AI-round button was clicked. The member's screen showed generated orders, including hundreds-of-MWh offers and an aggregate1,145.739MWh ask at01:00–02:00. These are synthetic fixture observations, not measured real-market calibration.

A member entered60MWh at80yuan/MWh for October3 at12:00–13:00. The screen changed quota700→699, pending0→60 and available63.596→3.596. Human-owned seat had no preceding NPC order. Cancellation and far-date UI checks continue; full market behavior, narrow view and restart acceptance remain pending.

Management regression: four existing tests passed39.865s. Python and JavaScript syntax checks passed. This is a bounded integration result, not completion or release approval.

## Additional visible checks (2026-10-14 UTC)

On the 4f9f9e14 engine, in our own cloud Chrome, the independent cement member
submitted 60 MWh at 80 yuan/MWh and cancelled the exact order. Quota moved
700 → 699 → 698; pending volume returned to zero and available volume to
63.596 MWh. The October 31 tab also contained NPC bids and offers, confirming
activity beyond D+2. These observations are synthetic, not calibrated market proof.

After a real service restart, the existing member, room, date, clock 10:15 and
quota 698 recovered. An old recovery string remained in the DOM but its notice
had no `show` class and was absent from the screenshot; it was not a visible
blocking message. A separately timed archive replay took 36.4 seconds.

The next front-end-only change reuses the authoritative POST snapshot when the
request's account/room/actor and current selected day still match. Other days
still fetch their own snapshot, including a date changed during the read.
Five focused regression checks passed. A real second submit/cancel cycle then
moved 698 → 697 → 696 and restored capacity; no action was resubmitted after a
UI locator timeout. Observed completion bounds were 11.2/7.9 seconds, not exact
server timings. Latency remains under investigation, so this is not final release
acceptance. Screenshots and local room archives remain under output/solar-candidate.
