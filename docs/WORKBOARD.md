# Work board (one owner per item). Updated 29 Nov 03:00 by the controller session.

Rule: if it's not your row, don't touch it. Need something from another row? Message its owner. New work comes from Tanmay through the controller.

| Item | Owner (session) | Status |
|---|---|---|
| Coordination, live demo stack (:6262/:8282, Hermes on Colab), batches, BUILD_FACTS | controller (tanmay@eniac, ~/Desktop/hackatum) | running |
| Twin keep-or-drop batch (shield vs shield_twin, 40 runs, twin-v2 @ 6482adf) | controller | running |
| Live Hermes report, 2-3 cycles | implementer (tanmay@eniac, hackatum26-2c) | done 01:14: calm, 13 commands, 0 held; needs a hazard |
| Shield code on tanmay/mvp-shield (rules, proxy, belief, tests, tasks via /opsx) | implementer | idle; new code only when Tanmay assigns |
| Integration: ONE branch merging mvp-shield + twin-v2 + parth/* + sriyash work (integrate/main) | Sriyash's session (sriyash/hackatum-claude-3) | in progress; PR to Tanmay. Nobody else merges branches. |
| Pitch deck (one deck: ~/Desktop/pitch-deck, headless agy + team script) | controller | in progress; Sriyash's claude.ai deck stopped, its script is the input |
| Twin code (twin.py, replay.py, decide_belief) | second session (twin branch) | fixes only on request |
| Judge Q&A prep (docs/judge-QA.md) | second session | done, merged into integrate/main @ 3cffb97 |
| Deaths study: are the tick-0 deaths unpreventable; best people-saving logic under D0; twin quality (opt-in, own branch) | second session (assigned by Sriyash) | in progress; behaviour changes are Tanmay's call |
| Twin brake W-03T (layer cuts power + water when the twin predicts a save) | Sriyash's session, branch sriyash/w03t | opt-in, NOT in integrate/main; numbers pending; Tanmay decides |
| Small D0 fixes: HELD=<value> head, tier-2 tag, twin warm-up | implementer | done 54c1d40, merged |
| Task 2.12 aviation/rail items 1-5, 7 (actuator effects, gas evidence, degraded permissions, warning ownership, response window, isolated warning loop), flags default-off, branch tanmay/aviation | implementer | in progress, time-box 05:00 |
| Task 2.12.6 monitor with its own evidence (tools/oracle.py), branch tanmay/aviation-monitor | second session | in progress, time-box 05:00 |
| Per-seed ceilings (bench/ceiling.py, ceilings.csv, branch tanmay/ceilings) + batches incl. pace-1 no-watchdog | controller | ceiling done (90a4be1); pace-1 test running |
| Fly-by-wire framing (docs/improvements/fly-by-wire.md) | Parth (web session) | done; input for the deck |
| NEVER-AGAIN, blind judges | fork of controller | done |
| OpenSpec /opsx:update of design.md (+ remove personal name in tasks.md) | Baava's laptop (saket/hackatum26-claude-5) | in progress; pushes to baava/design only |

Open decisions (Tanmay): gas needs fire signs (after the live imagined fire); live fire test; frozen-at-zero presence gap 1/2/3; R-PWR-02 narrowing; twin keep/drop after the batch.
