# Current public-belief browser evidence

Runtime 84956503d1727850d8f38cb36d32395bdf820c73f005284c2692d1ba9199ba0a.
Own cloud Chrome, desktop CSS viewport 1180px. Isolated synthetic room
7658ddc6e098, 1350 registered entities, 30x quantity, October 1–3,
enterprise policy and timed 5-minute trading window selected through the UI.

Observed through actual visible UI, October 14 UTC:
- 22:51–22:52: bootstrap isolated administrator, create room/member, assign
  cement002, log in through independent member browser context, start.
- 22:53:06: live NPC book visible with multi-hundred-MWh orders before any
  human trade or manual AI action. Admin showed timed trading running.
- 22:53:30: submit 60 MWh at 80 yuan/MWh for October3 12:00–13:00.
- 22:54:05: page without refresh showed 11:00, accepted order, 699 actions,
  60 MWh pending and 3.596 MWh still available.
- 22:54:20: selected exact order2149 and submitted cancellation once.
- 22:54:34: cancellation succeeded, pending0 and available63.596 restored;
  admin independently showed11:30 running. The user-facing header continued
  updating without a refresh. No manual AI-round or tick was used in this flow.
- 23:08: room was at October3 final delivery boundary. Journal contains two
  organizer advance commands at22:58:32 and23:01:39; these are not evidence of
  autonomous cross-day phase progression. No such claim is made.
- 23:09: clicked final delivery completion, observed288/288 ended, opened
  participant settlement list and October3 detail. It correctly says provisional
  (short exercise ends before month-end reference closure), not final monthly.
- Downloaded actual Excel from detail. ZIP integrity and worksheet XML parse
  passed: 61338bytes, one sheet,97 rows (header+96 quarters), SHA256
  50d467452a8cf2487bb58fbb96e16babf629786501cc55308a40eb82b9316260.

The read-only SQLite audit file demonstrates the actual arrival batch retained
24 public beliefs, including issuance, method, delta, scenario prices and notice
IDs. It does not substitute for UI evidence. Synthetic account stores are not
uploaded. Screenshot shows the timed member view after cancellation.

These are bounded desktop/clock/trade/settlement checks. Previous df72 narrow
checks are version-pinned; no claim of new 390px or all-role blind completion.

### Restart and narrow follow-through, 23:14–23:22 UTC

Stopped and restarted the local native Terminal service. The existing member page
showed authoritative recovery progress1/132 then87/132, then returned the three
settlements; the room remained ended288/288 with698remaining declaration actions.
The last recovery text became visually transparent but remained in the accessibility
tree. CSS now hides expired notice visibility; actual refresh still announces
“盘口已刷新”, then role-status count returns to0after expiry.

Native browser resize and125%zoom yielded400x606CSSpx (not a390px mobile device).
Collapsed the menu; all13quote columns retain table-cell display. Ended-room
submission is disabled. Opened settlement through its actually visible name text,
not a center click obscured by sticky operation columns. The former unwrapped
export footer clipped the Excel action; it now wraps within the dialog.
Screenshots narrow-ended-book.png and narrow-settlement-fixed.png document this.
Clicked the visible Excel action at this width:61338bytes, ZIP CRC valid, SHA256
50d467452a8cf2487bb58fbb96e16babf629786501cc55308a40eb82b9316260, identical to
the earlier desktop settlement-20261003.xlsx. This check did not repeat a live
narrow order on runtime849565; the earlier live narrow submit/cancel is pinned
to df72 and remains separately identified.
