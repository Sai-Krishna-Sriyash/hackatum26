# CHECK24 candidate: the codebase's unwritten rules

> CANDIDATE, not active. If picked, write it as an OpenSpec change in `openspec/changes/`.

Challenge: visualise and judge 3 repos (shared: ls1intum/Artemis; 2 more, 2+ years old, 300k+ LOC). Jury: actionability, traceability, understandability, robustness, efficiency (AI only where deterministic analysis can't do it). Bonus (tiebreaker only): before vs after March 2025.

1. **Idea:** infer the architecture rules a repo mostly follows from its own call and import graph (e.g. "97 % of calls go web -> service -> repository"), let a reviewer approve each rule, then rank violations by impact with graph path and exact lines. The LLM only names rules and writes judgements over the facts.
2. **Demo moment:** replay three real Artemis PRs: a new violation, an old one, an approved exception. Click a finding, land on the graph path and the lines. Then "intent vs effect": the PR said "add caching", its footprint added a dependency cycle.
3. **Why not simple:** repo-specific rules, not generic metrics; same top findings every run; drift measured per rule before vs after March 2025.
4. **Kill criterion:** no usable graph of Artemis (entire-graph or CPG) by Saturday 12:00.

Edge: Tanmay (static analysis, CPG), Parth (evidence-based judging, map page), Baava (frontend).
Prior art to avoid copying: SonarQube map, CodeScene hotspots, CodeRabbit PR summaries, archcheck (early, mentions repo-inferred rules).
