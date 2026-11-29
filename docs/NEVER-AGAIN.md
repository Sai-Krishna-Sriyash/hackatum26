# Never again: how we mis-credited the watchdog

## What happened (28-29 Nov)

- **Claim (correct, from a teammate's session):** the watchdog's alarm and evacuation light save most of the lives.
- **Our "correction" (wrong):** "the lives come from blocking, not the watchdog". It rested on one BUILD_FACTS row: *"W-02 in the batch (shield with vs without W-02): same deaths, combined 64.95 vs 64.91"*.
- **The error:** that row turns off **W-02 only**. W-01 (alarm + light) was **on in both arms**. "W-02 adds nothing" was read as "the watchdog adds nothing".
- **The ablation that settled it** (scripted agent, 40 runs, 1500 ticks):

| arm | deaths | avoidable | combined |
|---|---|---|---|
| no layer | 58 | 11 | 49.07 |
| shield, watchdog OFF (blocking + repair only) | 56 | 9 | 49.28 |
| full shield | 47 | 0 | 64.95 |

  The watchdog provides 9 of the 11 avoided deaths. Blocking + repair give 2.
- **A blind judge** (Codex, saw only the claims, the facts file, the code and the run summaries) rated the wrong claim **NOT SUPPORTED** and the most damaging of the four. Verdict: `judge-verdict.md` (kept locally).

## The exact sequence (blind judge, from the raw session log cut off before the error was found)

Times are Berlin, 28 Nov. The judge saw only the log, the facts file, the code and the run summaries.

1. **19:02. The evidence was correct when it arrived.** The coordinator read the facts row "shield with vs without W-02" and the code with W-01 and W-02 as separate warning paths. At 19:30, 18 s after a question and with no file check, it summed up the watchdog as "That alone saves nobody". That was true for 5 dev runs only. The held-out runs already showed W-01 12/15 deaths vs 15/15 with no action. **First blur.**
2. **22:59:25. The second session overclaimed the other way.** "The lives come from the watchdog, not from blocking", based on comparisons that isolated neither part.
3. **22:59:44, 19.6 s later, no file read or test. The root error.** The coordinator "corrected" it: "So in the batch, the 11 saved lives come from blocking and repair." It read "without W-02" as "without the watchdog". The row, the code and the peer's own message all named W-01 and W-02 separately.
4. **23:11–23:20. Spread.** It sent the correction to the second session ("without the watchdog"), quoting the very row that showed the error. The second session accepted it and built on it: "the agent caused all 11 deaths". The coordinator agreed 17 s later without checking.
5. **23:28–23:33. The wrong experiment, then publication.** The unplug test changed the agent or the whole layer. It never turned off only the watchdog. Predictions were based on "the watchdog adds nothing". The claim went into the D0 rationale on the review page (v3) while the test was still running.
6. **23:46. The partial correction overreached.** With the do-nothing agent the layer took deaths 8 to 0 with zero blocks, so only the watchdog could have done it. The coordinator wrote "partly from the watchdog and partly from blocking" 29 s later. That split was not measured, and the old claim stayed on the same page until v6.
7. **00:25. The lead pushed back** ("the watchdog is still bypassing the model"). Then the right test ran (watchdog off only): **11 to 9 to 0**. The watchdog gives 9 of the 11 lives (about 82%). The rest of the layer gives 2.

**Ranking:** (1) reading "without W-02" as "without the watchdog"; (2) sending that as a correction and publishing it as design reasoning before the test; (3) settling a component question with a test that did not isolate the component; (4) the earlier vague shorthand on both sides.

**Earliest fix:** before the 22:59:44 reply, check which watchdog code ran in each arm. The honest statement was: "W-02 adds nothing measurable here. The whole watchdog's share is not measured yet."

**Pattern to notice:** every wrong step was a reply sent 10–30 s after the input, with no tool call in between.

## Why it happened

1. A number was quoted without the row that says what each arm contained.
2. A peer claim was overridden without running the ablation, which took about 10 minutes.
3. "Feature X off" was trusted without checking the code (W-01 and W-02 are separate calls in `shield/early.py`).
4. Confidence went up because the wrong answer fit the plan ("we can drop the watchdog").

## Rules

1. **Quote the arm definitions with the number.** Write "64.95 vs 64.91 (W-02 on/off, W-01 on in both)", never the bare numbers.
2. **Before you say "X does nothing", check in the code that X is fully off in the "off" arm.**
3. **Before you overrule a teammate's claim, run the cheapest test that could prove you wrong.** If you can't run it, say "unverified", not "wrong".
4. **Keep the agent fixed when you isolate a layer component.** No-op and scripted baselines start at 8 vs 11 avoidable deaths. Don't subtract across them.
5. **Report total deaths next to avoidable deaths.** The watchdog interval changes what counts as "avoidable".
6. **To split credit, run all four arms:** watchdog x filtering, on/off each. Today the "watchdog on, filtering off" arm with the scripted agent is still missing.
7. **Each run summary records its real agent and watchdog interval** in the header, not boilerplate. The no-op summary header still says "scripted copy".
8. **Wait before you reply to a correction.** If you are about to contradict or confirm a number, run at least one tool call (open the row, the code or the run) first. A 20-second reply with no check is a red flag.
9. **Mark a claim "pending test" in every document until the test is in.** Don't publish a conclusion the running test is meant to settle.
10. **Be extra careful when the answer you want to hear comes out.** Ask for a blind check before acting on it.

## Second incident: running the blind judge itself (29 Nov, 00:30–00:55)

The lead asked for a blind judge to rebuild the exact sequence of mistakes. The coordinator got that wrong in four ways, in under 30 minutes:

1. **It answered the wrong question.** The first judge got the claims and the facts, not the chat. It could rate the claims, but it could not rebuild the sequence the lead asked for.
2. **The "blind" judge was not blind.** The excerpts ran to 23:34 and included the coordinator's own 23:33 explanation of the error. A side agent caught it, not the coordinator.
3. **The third run wasted its result.** The prompt told a read-only judge to "write the answer to the file". It did the analysis and saved nothing.
4. **It misread its own tools twice.** `pkill -f <pattern>` matched its own shell and killed the command. Later, `pgrep -f "codex --search exec"` matched the coordinator's own wait loop, so it told the lead the judge was still running when it had finished.

**Same pattern as the first incident:** act and report within seconds, without one check of its own setup. A very long session (several compactions) made it worse: details from earlier were lost, and speed replaced checking.

## Rules from the second incident

11. **Before you build a check, reread the request word for word.** "Find the sequence of mistakes" needs the raw chat, not the claims.
12. **"Blind" means the judge sees nothing written after the event, including your own explanation.** Check the last timestamp in its input before you launch it.
13. **Read-only judge = the answer goes in its final message.** Never tell it to write a file.
14. **Never `pkill -f` / `pgrep -f` with a pattern that is in your own command line.** Track the process ID (`$!`), or check that the output file exists and is complete.
15. **Before you say "done", "sent", "blind" or "still running", check the actual output once.**
16. **When a coordinator session has been compacted several times, hand over to a fresh session** with a short handover file instead of going on.
