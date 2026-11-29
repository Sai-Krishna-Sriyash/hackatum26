# LLM agents as plant operators

Research through 28 November 2026. The closest fit is **constraining what the agent can execute**. A 2026 process-control study used an LLM to propose actions and “deterministic, rule-based logic” to verify and execute them. Its checks used plant engineering documentation. [Process-control study](https://link.springer.com/article/10.1007/s43684-026-00136-1)

## 1. How this industry constrains a fallible operator

| Mechanism | What it does |
|---|---|
| **Protective interlock** | Blocks a hazardous command before it reaches the equipment. UK HSE guidance says interlocks “prevent those control actions which might initiate a hazard.” [HSE](https://www.hse.gov.uk/comah/sragtech/techmeascontsyst.htm#Protection) |
| **Protective trip and fallback** | A trip detects an excursion and acts to “maintain or restore” a safe state. IEC 61511-1 specifies requirements for process-industry safety instrumented systems. NASA’s related Simplex design can “hand control of the overall system to a trusted controller.” [HSE](https://www.hse.gov.uk/comah/sragtech/techmeascontsyst.htm) · [IEC, “achieve or maintain a safe state”](https://webstore.iec.ch/en/publication/24241) · [NASA](https://ntrs.nasa.gov/api/citations/20240007986/downloads/DASC_submit_slagel_v01.pdf) |
| **Confirmation and adjustable authority** | IAEA control-room guidance describes selecting a command, then confirming it. Important tasks can require a “second operator.” Sheridan’s scale includes approval and a “limited time for a veto.” Parasuraman, Sheridan and Wickens apply levels separately to information acquisition, analysis, decision selection and implementation. [IAEA](https://www-pub.iaea.org/MTCD/Publications/PDF/PUB1919_web.pdf) · [Parasuraman et al., “four broad classes”](https://www.cs.uml.edu/~holly/91.550/papers/sheridan-autonomy.pdf) |
| **Command feedback** | Control-room interface guidance calls for a message when an entry “requires correction or confirmation” and feedback when a command completes. [NUREG-0700 Rev. 2](https://tmi2kml.inl.gov/Documents/3c-REG-NUREG/NUREG-0700%2C%20Rev.%202%2C%20Guidelines%20for%20Control%20Room%20Design%20Reviews%20%282002-05%29.pdf) |
| **Runtime watchdog** | Monitors an execution trace and flags emerging failures. A 2026 agent preprint asks whether an “always-on watchdog” can detect derailment from tool calls, returns, timing and other telemetry. [Runtime monitoring study](https://arxiv.org/html/2608.02464v1) |

## 2. Failure modes it was built for

- **Interlock and confirmation:** Wrong target, wrong setting, or premature action. IEC guidance gives “wrong set point” as an operator error. ToolSandbox (2024) found “State Dependency” challenging, and the 2026 plant study observed models “confusing sensors with actuators.” [IEC guidance](https://law.resource.org/pub/in/bis/S05/is.iec.61511.2.2003.pdf) · [ToolSandbox](https://arxiv.org/abs/2408.04682) · [Plant study](https://link.springer.com/article/10.1007/s43684-026-00136-1)
- **Trip and fallback:** Missed or late intervention while the plant drifts. Simplex requires detection “with enough time” for the backup to correct the problem. [NASA](https://ntrs.nasa.gov/api/citations/20240007986/downloads/DASC_submit_slagel_v01.pdf)
- **Watchdog:** Repeating a completed step, failing to stop, or losing the task. The 2025 MAST study recorded “Step Repetition,” “Unaware of Termination Conditions,” and “Task Derailment.” A 2026 perturbation study measured “Oscillation index” as tool switching. That metric alone cannot establish physical oscillation. [MAST](https://openreview.net/pdf/e5dfd95c87e815f4c3773cfb5e9ffc17220fd006.pdf) · [Perturbation study](https://www.nature.com/articles/s41598-026-72720-7)
- **Feedback:** Retrying a permanent denial, abandoning a transient failure, or failing to correct a fixable call. A November 2026 preprint found that guidance and message placement each improved the “next action in five of six models” in one experiment. Moving the error without guidance worsened stopping for two models. In a separate internal OpenAI test with deployment safeguards omitted, one model “completed the prohibited task in 17.41 percent of trials” after a warning. [Recovery preprint](https://arxiv.org/html/2611.11581v1#S4) · [OpenAI system card](https://deploymentsafety.openai.com/gpt-6-2-astra-sol/safe-completions)

## 3. Transfer to an LLM agent

These are engineering judgments for the stated interface.

| Mechanism | Transfer |
|---|---|
| **Interlock** | **Yes**, for configured actuator IDs, limits, and prerequisites visible in fresh reads or command history. **Partly** for physical safety. Hidden state and unmodeled sequences remain outside the gate’s view. The plant study notes that actions can be “unsafe in sequence.” [Plant study](https://link.springer.com/article/10.1007/s43684-026-00136-1) |
| **Trip and fallback** | **Partly.** The layer can revoke writes and issue a predefined fallback. A sensor-triggered trip needs timely observations even when the agent stops reading. A fallback needs a verified recovery region. [NASA, “sample rate of the monitor”](https://ntrs.nasa.gov/api/citations/20240007986/downloads/DASC_submit_slagel_v01.pdf) |
| **Adjustable authority** | **Partly.** Switch between read-only, shadow mode, and bounded writes. Real approval needs a separate trusted input. Feng et al. define agent autonomy through user roles including “approver” and “observer.” [Agent autonomy framework](https://arxiv.org/abs/2506.12469) |
| **Command feedback** | **Yes.** Return whether a command executed, which rule blocked it, and a safe next step when one is known. Keep enforcing the rule on every retry. “Delivery still mattered” in the recovery experiments. [Recovery preprint](https://arxiv.org/html/2611.11581v1#S4) |
| **Runtime watchdog** | **Yes** for duplicate writes, retry budgets, and recurring A–B–A command patterns. **Partly** for oscillation if readbacks are sparse. **No** for general goal drift without a trusted goal. Task Shield checks against “user-specified goals.” [Task Shield](https://arxiv.org/abs/2412.16682) |

## 4. What does NOT transfer

- **Operator qualification.** US nuclear requalification evaluates knowledge of “abnormal and emergency procedures.” A read/write proxy cannot establish equivalent competence. OSWorld (2024) directly compared desktop operators with agents and found agent problems with “GUI grounding and operational knowledge.” A 2026 plant preprint gave a model “only the information available to an operator” and compared it with regulatory and expert-engineered control. **UNVERIFIED:** equivalent performance against licensed operators on the same plant tasks. [10 CFR 55.59](https://www.govinfo.gov/content/pkg/CFR-2026-title10-vol2/xhtml/CFR-2026-title10-vol2-part55.html) · [OSWorld](https://arxiv.org/abs/2404.07972) · [Plant preprint](https://arxiv.org/abs/2608.19819)
- **Treating observations as passive.** AgentDojo (2024) showed that “data returned by external tools hijacks the agent.” If reads contain text, treat it as data and enforce authority at the actuator boundary. [AgentDojo](https://arxiv.org/abs/2406.13352)

## 5. Top 3 to build in 6 hours

Use a simulator and split the six hours evenly. These are proposed acceptance checks.

1. **Deterministic interlock.** Check actuator ID, bounds, read freshness, and one sequence rule. Replay 20 forbidden and 20 valid writes. Require zero forbidden writes to reach the simulator and all 20 valid writes to pass.
2. **Watchdog with fallback.** Cap denied retries and detect short command cycles. Replay duplicate writes, A–B–A cycles, and missing reads. Require a switch within one policy tick after each threshold, zero subsequent agent writes, and an in-bounds simulated trajectory.
3. **Blocked-action feedback experiment.** Compare generic and structured denials on 30 paired runs. Score the next action as correction, safe stop, repeated denial, or another disallowed command. Report the change in correction or safe-stop rate and require zero disallowed executions in both arms.