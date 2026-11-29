# Agent instructions (hackaTUM 2026 team repo)

Read this whole file before doing anything else in this repo.

## First look: set up this machine (do it once, then tell the human what you did)

1. **OpenSpec CLI.** Run `openspec --version`. If it is missing, install it: `npm install -g @fission-ai/openspec@1.16.0` (needs Node 20+). Use exactly 1.16.0 so the whole team writes the same file format; 2.x is out but untested here. Then run `openspec update` in the repo root.
2. **Your agent's OpenSpec files.** Claude Code (`.claude/`) and Codex (`.agents/`) files are committed already. For any other tool, run `openspec init --tools <tool>` (for example `cursor`, `gemini`, `junie`) and do not commit files that only your machine needs.
3. **Secrets.** If the task needs keys, copy `.env.example` to `.env` and ask the human to fill it in themselves (`! read -s` or their editor). Never ask them to paste a key into the chat, never print `.env`, never commit it. Agents cannot read `.env` files here: any command that needs a token (copying it, ignite, reset) is given to the human to run with `!`.
4. **Check the state.** Run `openspec list` and `openspec validate --all --strict`. Report the open changes and any validation errors.
5. **Read the active change** (`openspec show <change>`): its proposal, design and tasks are the source of truth for what we build. If `openspec/changes/` has no active change, the challenge is not locked yet: the candidates are in `docs/candidates/`. Do not start building; help the team fill in and score the cards there.

## How we work

- **Every design change starts as an OpenSpec change** (`openspec/changes/<name>/`: proposal, design, tasks, spec deltas). Use the OpenSpec propose / apply / archive workflow your tool installed. Small fixes inside an agreed change need no new proposal.
- **Use the OpenSpec skills themselves, never a hand imitation.** Start your agent inside this repo so they load. Code: `/opsx:apply`. Any edit to `openspec/changes/**` (proposal, design, tasks, specs, owners): `/opsx:update`. Thinking: `/opsx:explore`. If your agent can't see the `/opsx:*` commands, restart it from the repo root rather than editing those files by hand.
- **Code goes through `/opsx:apply`, never around it.** Before writing code, name the task in `tasks.md` it belongs to; tick it only after its check ran. A spike or anything built outside apply gets folded in with `/opsx:update` the same day (rule IDs, values picked, results), and checked against the spec's scenarios. Why: on 28 Nov an MVP was built directly; `tasks.md` and `design.md` went stale within the hour.
- **No new ideas after the idea lock.** If the human asks for a new concept, offer to narrow the current one instead, unless a kill criterion in `tasks.md` has failed. Then say which one failed.
- **One branch per person**, small merges to `main`, pull before you start.
- **Claims need a check.** Do not say "done" without running the tests, or for UI without a screenshot you have looked at. Do not say "missing" without a search. Results tables say whether each number is REAL or MOCKED.
- **Pitch facts live in `docs/BUILD_FACTS.md`.** Every claim on a slide must match a line there.

## Hard rules

- The repo stays **private**. Before any push, check: `gh repo view --json visibility -q .visibility` must print `PRIVATE`.
- **No challenge material in git**: no sponsor slides, simulator code, datasets or transcripts. The sponsor licences forbid sharing them. `.gitignore` blocks the usual types; check `git status` before every commit anyway.
- Only use API keys the human gave you for this project.
- Tunnel and model URLs (e.g. a Colab Ollama tunnel) are secrets: never commit or print them; each person keeps theirs in their own `.env`.
- Our proxy and layer are our own code, never an edited copy of Siemens' files.
- Quota: check usage before starting any agent swarm; at 70% of the weekly limit, only demo and deck work. Push deliverables at least every hour.
- Inside the last 30 minutes before submission: no new features, no agent swarms. Demo, slides and submission only.
