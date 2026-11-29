*Late November 2026. The strongest transfer is automatic protection that can act while the agent is silent. With access limited to the agent’s reads and commands, the layer can only protect against conditions it can observe in time.* [IAEA SSR‑2/1, requirement 7, “automatic actuation of safety systems”](https://nucleus.iaea.org/sites/nss-oui/Published%20Chunks/m_daad92bb-3bb0-4445-a6ec-a287e55e9664/c_cbb6cfc8-e243-4597-a904-6d9156e91fa5__50_0.Html)

## 1. How this industry constrains a fallible operator

- **Reactor protection and defence in depth.** Reactor protection automatically trips the reactor or starts other safety systems when required. Defence in depth uses multiple layers with as much independence as practicable. Process plants use safety instrumented systems to reach or maintain a safe state. [10 CFR 50 Appendix A, criterion 20, “initiate automatically”](https://www.govinfo.gov/content/pkg/CFR-2026-title10-vol1/pdf/CFR-2026-title10-vol1-part50.pdf) · [IAEA SSR‑2/1, “independent as far as is practicable”](https://nucleus.iaea.org/sites/nss-oui/Published%20Chunks/m_daad92bb-3bb0-4445-a6ec-a287e55e9664/c_cbb6cfc8-e243-4597-a904-6d9156e91fa5__50_0.Html) · [IEC 61511‑1, “achieve or maintain a safe state”](https://webstore.iec.ch/en/publication/61289)
- **Permissives and interlocks.** A start permissive checks conditions before startup. An interlock can also stop running equipment when a required condition fails. [Rockwell PlantPAx, “must be made to start” and “stop or de-energize”](https://compatibility.rockwellautomation.com/GeneratedReleaseNote.aspx?pdf=0&v1=59669&v2=59669)
- **Cause-and-effect matrix.** Rows list deviations. Columns list responses. Each marked cell specifies which response a deviation calls for. [ABS guidance, “the intersection cell … defines the relationship”](https://ww2.eagle.org/content/dam/eagle/rules-and-guides/current/design_and_analysis/215_fmea/FMEA_GN_e-Mar18.pdf)
- **Delayed credit for operator action.** Canadian reactor-design rules generally require at least 30 minutes inside the control room and one hour outside it, measured from indication to when action is required. Justified alternatives are possible. These are safety-analysis assumptions about when the design may rely on the operator. [CNSC REGDOC‑2.5.2 v2 §6.10.5, “include diagnostic time” and “alternative action times may be used”](https://www.cnsc-ccsn.gc.ca/eng/acts-and-regulations/regulatory-documents/published/html/regdoc2-5-2-v2/)
- **Independent verification and two-person checks.** A second person can independently verify equipment position afterward. For selected operations, both independently identify the component and agree on the action before it proceeds. [DOE‑HDBK‑1226, “concurrent dual verification”](https://www.energy.gov/documents/doe-hdbk-1226-2019pdf)
- **Alarm management.** ISA‑18.2 manages the alarm lifecycle. EEMUA 191 gives design and management guidance, including priority assignment. [ISA, “identification and rationalization”](https://www.isa.org/standards-and-publications/isa-standards/isa-18-series-of-standards) · [EEMUA 191, “Alarm priority matrix”](https://www.eemua.org/getattachment/9d3f8071-55c3-49bf-a74a-3bf6ad4a2e0f/Contents-EEMUA-Publication-191-Edition4-November-2024.pdf)
- **Human reliability analysis.** THERP estimates omission and commission errors. SHERPA identifies task-level errors in action, checking, retrieval, communication and selection. HEART adjusts baseline human error estimates for conditions that make errors more likely. [NUREG/CR‑1278, “errors of omission and errors of commission”](https://digital.library.unt.edu/ark%3A/67531/metadc1097337/m2/1/high_res_d/5752058.pdf) · [Embrey, “Operation in wrong order”](https://www.researchgate.net/publication/372340917_SHERPA_A_Systematic_Human_Error_Reduction_and_Prediction_Approach_to_modelling_and_assessing_human_reliability_in_complex_tasks) · [Bell and Williams, “Error Producing Conditions”](https://doi.org/10.1080/09617353.2015.11691047)
- **Procedure adherence.** Operators follow written procedures. Step-by-step checklists track completion. [IAEA SSR‑2/2, “Strict adherence to written operating procedures”](https://nucleus.iaea.org/sites/nss-oui/Published%20Collections/m_75d87c76-77bf-4e42-b516-3b55ca01bd2b/m_75d87c76-77bf-4e42-b516-3b55ca01bd2b__42_0.Html) · [THERP handbook, “checking off each item as completed”](https://digital.library.unt.edu/ark%3A/67531/metadc1097337/m2/1/high_res_d/5752058.pdf)

## 2. Failure modes it was built for

| Mechanism | Operator error or failure addressed |
|---|---|
| Protection and defence in depth | Missed or late intervention. A mistake can also defeat one layer. [IAEA, “human induced events”](https://nucleus.iaea.org/sites/nss-oui/Published%20Chunks/m_daad92bb-3bb0-4445-a6ec-a287e55e9664/c_3284fa2e-9ff5-4e6e-8023-7c338ffc0850__11_0.Html) |
| Permissives and interlocks | Starting before prerequisites hold or leaving equipment running after conditions change. [Rockwell, “Interlocks are always evaluated”](https://compatibility.rockwellautomation.com/GeneratedReleaseNote.aspx?pdf=0&v1=59669&v2=59669) |
| Cause-and-effect matrix | Inferred target: choosing the wrong response or omitting one of several required responses. [ABS, “system responses and their resulting effects”](https://ww2.eagle.org/content/dam/eagle/rules-and-guides/current/design_and_analysis/215_fmea/FMEA_GN_e-Mar18.pdf) |
| Delayed credit | Detecting, diagnosing or acting too late. [CNSC, “detect and completely diagnose the event”](https://www.ccsn.gc.ca/eng/acts-and-regulations/regulatory-documents/published/html/regdoc2-4-1/index.cfm) |
| Independent verification | Wrong component, wrong operation or wrong final position. [DOE, “incorrectly identified the equipment”](https://www.energy.gov/documents/doe-hdbk-1226-2019pdf) |
| Alarm management | Missing an urgent alarm in a flood or diagnosing it too slowly. [HSE, “prevent masking and flooding”](https://www.hse.gov.uk/comah/sragtech/techmeassigns.htm) |
| Human reliability analysis and procedures | Analysis exposes omitted, mistimed and wrong-object actions. Checklists help prevent skipped steps. [Embrey, “Operation mistimed”](https://www.researchgate.net/publication/372340917_SHERPA_A_Systematic_Human_Error_Reduction_and_Prediction_Approach_to_modelling_and_assessing_human_reliability_in_complex_tasks) · [THERP handbook, “errors of omission are much less likely”](https://digital.library.unt.edu/ark%3A/67531/metadc1097337/m2/1/high_res_d/5752058.pdf) |

## 3. Transfer to an LLM agent

These are design judgments for the stated interface.

| Mechanism | Transfer |
|---|---|
| Protection and defence in depth | **Partly.** Trip on a fresh observed hazard. Shared telemetry and actuation can fail together. |
| Permissives and interlocks | **Yes for observable conditions.** Block starts on missing, stale or unsafe evidence. Stop on an observed violation. |
| Cause-and-effect matrix | **Yes for observable rows.** Encode each trigger and response. Confirm effects when readback is available. |
| Delayed credit | **Partly.** Use a timer and automatic fallback. Proving the plant can tolerate the interval requires plant dynamics. |
| Independent verification | **Partly.** Independently check command rules and available readback. **No** for literal two-person verification through this interface. |
| Alarm management | **Partly.** Prioritize and deduplicate observed events. Delivery can wait until the agent’s next call. |
| Human reliability analysis | **Yes** for trace-based fault tests. **No** for importing human error rates. |
| Procedure adherence | **Partly.** Enforce observable step order and readbacks. Field checks require another evidence channel. |

## 4. What does NOT transfer

- An agent’s confident claim that a check passed can be fabricated. Require observed evidence. [NIST AI 600‑1, “confidently stated but erroneous or false content”](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf)
- Text returned by a tool can steer the agent through embedded instructions. Keep safety decisions in deterministic rules. [InjecAgent, “malicious instructions are embedded within the content”](https://arxiv.org/abs/2403.02691)
- **UNVERIFIED:** Any LLM error probability borrowed from THERP or HEART. THERP’s estimates concern human performance. [NUREG/CR‑1278, “human error probabilities”](https://digital.library.unt.edu/ark%3A/67531/metadc1097337/m2/1/high_res_d/5752058.pdf)

## 5. Top 3 to build in 6 hours

1. **Command gate.** In a toy simulator, block all 30 invalid, unsafe or stale-evidence starts. Pass all 10 valid starts.
2. **Automatic fallback.** Run 20 hazard traces with a silent agent. Dispatch the fallback within one simulator tick of the trigger or evidence timeout in every trace.
3. **Procedure state machine.** Reject all 15 skipped, reordered or wrong-target commands. Complete all five valid sequences using simulated actuator readback.