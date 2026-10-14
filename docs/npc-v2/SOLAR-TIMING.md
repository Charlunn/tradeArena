# Solar timing candidate — 2026-10-14

Status: causal correction candidate, not full-market or browser acceptance.

The old shared world used a fixed 06:00–18:00 sine envelope, with its peak at 12:00 Beijing time, regardless of date or longitude. The candidate uses NOAA's fractional-year equation of time and solar declination to calculate solar altitude at a synthetic representative point (36 N, 100 E, UTC+8). These are explicit training assumptions, not actual power-station coordinates.

Source: https://gml.noaa.gov/grad/solcalc/solareqns.PDF

The positive altitude projection is normalized to that date's local-noon peak. This changes timing and daylight duration while leaving the configured resource amplitude, installed capacities, random-weather streams and price limits alone. It is not a panel-plane irradiance or PV-output model. Seasonal resource presets remain synthetic calibration assumptions, not validated historical fits.

The same geometry now feeds actual shared-world dispatch, published multi-day forecasts using each target date, own-generator forecasts, rooftop PV and the reachable solo-session solar quote. Legacy research helpers retain their legacy curves and are not the shared physical authority. Normal archive fingerprinting includes the new module; the separate world-training manifest also names it. Old archives remain pinned to their original code; never reinterpret them with this candidate.

Evaluation: an identical 1,350-subject October12 seed42 no-NPC single-day pair isolates the physical change. Weather equality, interval energy balance, solar availability, imports, thermal output, line use and RT/DA prices are reported. This does not establish NPC behavior or empirical market fit. January–August observed prices are not a same-season target for an October fixture.

Initial paired observation: later afternoon solar availability rises and several afternoon prices fall, but a quarter at12:15 and two quarters around18:30–18:45 need imports in the candidate. The data show thermal output is lower following changed earlier dispatch; constrained sequential operation can raise a later marginal price despite additional solar. These increases are retained, not hidden or overwritten. Further causal inspection and current-runtime integration checks remain required.
