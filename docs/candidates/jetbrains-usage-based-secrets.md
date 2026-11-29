# JetBrains candidate: secrets by where they are used

> CANDIDATE, not active. If picked, write it as an OpenSpec change in `openspec/changes/`. A fuller plan exists outside this repo (JetBrains_Challenge_Plan.md, JetBrains_vs_Siemens.md).

Challenge: mask secrets before code goes to a cloud agent, restore them byte for byte. Automatic score on hidden repos (recall, precision, round trip, syntax, consistency, time limit) plus a jury demo; up to +10 % for running in JetBrains Air. Only Mellum allowed as a model; no other learned weights, no off-the-shelf scanners.

1. **Idea:** decide by usage, not name: trace values back from credential sinks (connect calls, auth headers, SDK constructors) through assignments, concatenation and decoding; spread the decision to every occurrence of the same value. Mellum only for repo-level facts (internal domains, sensitive functions), one call per repo.
2. **Demo moment:** a real agent in Air works on a sanitised copy of the repo and returns a working patch with values restored, while a side panel shows exactly what the cloud model saw.
3. **Why not simple:** holds up on the hidden set's new disguises, because API signatures don't change between repos even when names do.
4. **Kill criterion:** usage tracing doesn't beat the rules-only score on held-back dev repos by Saturday 18:00.

Prior art: gitleaks, TruffleHog, GitGuardian AI hooks, Cover, og-local, LiteLLM + Presidio (Presidio is banned: learned model).
