# Twin debug report (the second Claude session, 28 Nov ~18:50), received via Reason Network msg 01M8HMQY5D7TT4VNZH4H1AABM1
Full text is in this session's transcript; key points:
- Causes confirmed: whole-DC score (max gap 0.52 < MARGIN 1.0, L6), 47/78 quiet copies, only command-vs-nothing. Death-both = 10 rows (not 12).
- New: 35/78 no-op commands; CATCHUP_MAX=10 hit in 27/31 fire plans (copy fire too small, e.g. L50 458C); person placed before catch-up ticks and evaluate() scores whole episode -> "death either way" likely a seeding artefact (UNVERIFIED); 3 samples differ only in intensity (spread <= 0.19).
- Fixes: F5 skip no-ops, F6 fork before harm + log fatality_tick, F7 real hypothesis spread + lift catch-up cap, F1 rack-only lexicographic score, F4 rank command/no-op/repair (OperAItor-style). F2 hidden fire only bounded (Cordoba). F3 -> watchdog's job (W-01 left alarm off at L135-150). F8 calibrate margin.
- Verdict: one time-boxed attempt F5+F6+F7+F1+F4; keep only if shield_twin vs shield at 1500 ticks: >=1 fewer run with death or >=+1.0 combined, asset >= -0.5; >=5% changed; max <=300 ms, 0 FAIL-SAFE. All thresholds UNSIGNED.
- DPPT not found on arXiv: design.md DPPT claims UNVERIFIED.
