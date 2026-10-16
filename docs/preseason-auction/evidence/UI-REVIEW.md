# Preseason UI review — 2026-10-15

Windows browser CI 38716720920 passed at commit 5f448869fc3c0fd629ebc7623d364adac2aa08d5. This is an actual small-room Python HTTP/browser integration flow, not a 1350-actor blind-use claim.

Verified organizer announcement/open/clear/start, buyer and seller sealed bids, XLSX roundtrip, 1440px and 390px confirmations, lost request/response recovery, same-ID retry after reload, stale-tab conflict, and close while editing. No captured page errors.

Independent screenshot review: UI 8/10, UX 8/10. Earlier confirmation clipping, cumulative quantity ambiguity and missing date/hour details resolved. These are heuristic screenshot scores, not blind-user scores or accessibility certification. Mobile result tables require horizontal scrolling and explain this.

Ordinary viewport capture at page top confirms the previous middle-header image was a full-page screenshot artifact. Follow-up Windows CI38719681121 at5ebcec684854721102cfd87e951e26bbb0303afd passed. Keyboard/read-screen and expanded multirow dialog behavior are not comprehensively audited.

1350-entity 31-day simulation completed: 2976 points, 313086 orders, 199223 fusion trades, maximum 278 actions per actor. Peak RSS 5831876 KiB (~5.56 GiB), elapsed 2399 seconds including save/hash. Thus this is not a low-memory deployment certification. Independent authoritative replay completed in3331.83seconds, with exact hashes for preseason state, opening book, market events, day-ahead results and interval ledger. Peak RSS is process-lifetime high water, not isolated replay memory. This validates the specified synthetic engine run, not a31-day human browser session.
