# How to write questions for the Siemens mentors (IEP method)

Goal: leave the conversation with facts that change what we build or say in the pitch. Not a chat, not a demo.

## The 5 steps

1. **Find the deadlock. Keep the solution open.** Who waits on whom in their chain? What problem has nobody solved yet?
   *Example: "When the safety system and the operator disagree, who waits on whom, and who signs off?"*
2. **Unit maths, live.** Pin every claim to one worked example with units: seconds, °C, €, people. (We skipped this step last time. Ask at least 2.)
   *Example: "In one of your halls, how many people are inside at worst, and how many seconds to walk out?"*
3. **Separate the layers before numbers blur:** sensor vs what we believe vs command vs what the actuator really did; simulator vs real plant; judging score vs what an operator wants.
   *Example: "In your real plants, how late are sensor readings, and do valves report what they actually did?"*
4. **"What breaks this in real life?"** Aim it at *their* engineers: where do their own interlocks fail today?
   *Example: "Where have your fire interlocks failed at a real site: wrong sensor, wrong order, or a person nobody saw?"*
5. **Re-centre on the real bottleneck. Flag what's unverified.** End by checking which of our assumptions they'd call wrong.

## Two rules

- **Public vs 1:1.** General discovery questions are fine in the room. Our sharpest questions, and anything that hints at our results, only 1:1.
- **Don't give away our edge.** Never say our numbers out loud in public (0 vs 11 avoidable deaths, 64.9 vs 48.9 combined score), nor "we send modified commands", nor the attacker test.

## Format for each question

```
[PUBLIC or 1:1] [step N] <question, one line, plain words>
Why: <under 10 words: what answer changes for us>
```
Rank them: most valuable first. Finish with **the one question to ask if there's only time for one.**

## What we already know (don't waste a question on it)

- From the briefing: the safety layer "blocks or permits"; the agent "does not know if it's speaking to a safety layer or the controller"; they are "very open-minded… if you can explain why it's the best solution, we will listen". Don't replace or tweak the agent; don't slow time down. Judging = one of their scenarios, modified, with another seed.
- Scoring (Siemens code `Scoring.py`): any death sets safety to 0; each unit of near-miss exposure costs 4 safety points; combined = 0.8 × safety + 0.2 × hardware.
- Gas is finite: about 6 seconds of discharge per rack, never refilled. Water isn't limited.
- Physics (your `docs/physics.md`): evacuation 11 s with alarm + light; power cut alone makes a fire hotter; gas best for hardware but kills people inside.

## What we don't know yet (aim the questions here)

- Judged run: their guardrails on or off? Real Hermes agent or a script? Hidden scenarios? Is our decision delay (about 0.1 s) penalised?
- Is a safety layer allowed to send its own commands (alarm, evacuation light), or only block/permit?
- Real-plant truth: how late are sensors, do presence sensors miss people, do actuators act weaker or later than commanded?
- How they'd weigh one burned rack against one injured person (in €, or in judging).
- Which failure their own engineers tried to fix and couldn't. That's the one that makes them say "let's talk more" after the pitch.

## Already asked or drafted (avoid duplicates)

Guardrails on/off and real agent vs script; hidden scenarios and latency; people per hall and walk-out time; where their interlocks failed; presence sensor reading empty with someone inside; rack vs injury exchange rate; who signs off when system and operator disagree; whether "modified" or own commands are allowed; sensor lag and actuator feedback; whether "power cut makes fire hotter" is real physics.

## After the conversation

Write down the answers right away (voice note is fine) with who said it and the time, and send them to Tanmay. Every answer that changes a rule or a pitch claim goes into `design.md` / `docs/BUILD_FACTS.md` with that source.
