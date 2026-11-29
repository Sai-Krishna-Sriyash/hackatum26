# Aviation and rail safety for an LLM-controlled plant

*Research snapshot, 28 November 2026.*

## 1. How this industry constrains a fallible operator

| Mechanism | What it does |
|---|---|
| **Airbus fly-by-wire, normal and alternate law** | Normal law limits what pilot inputs can make the aircraft do, including excessive bank and load factor. Some malfunctions trigger alternate law, where available protections depend on the aircraft and failure. Airbus describes this as protection that “degrades following a predefined sequence.” [Airbus normal-law protections](https://www.airbus.com/en/newsroom/stories/2023-02-safety-innovation-7-flight-envelope-protection), [Airbus on alternate law](https://www.airbus.com/en/newsroom/stories/2023-10-safety-beyond-standard) |
| **TCAS II resolution advisory (RA)** | TCAS tells the crew how to adjust vertical rate to avoid a collision. The RA takes priority over conflicting air traffic control instructions. Stall, wind-shear and terrain warnings take priority over the RA. [EUROCONTROL system overview, “regulate or adjust their vertical rate”](https://www.eurocontrol.int/system/acas), [EUROCONTROL ACAS II Guide, “RAs take precedence over any ATC instructions” and “take precedence over an ACAS II RA”](https://www.eurocontrol.int/sites/default/files/2025-09/eurocontrol-safety-acas-guide-5-0.pdf) |
| **Autopilot authority and mode indication** | US transport-airplane rules require quick pilot disengagement, protection against unsafe speed guidance, and indication of active and armed modes, transitions and reversions. FAA guidance also addresses sustained operation at the “limit of its authority.” [14 CFR § 25.1329, “Quick disengagement controls” and “armed modes, transitions, and reversions”](https://www.faa.gov/sites/faa.gov/files/2022-11/25.1329.pdf), [FAA AC 25.1329-1C](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25_1329-1C_CHG2.pdf) |
| **Crew alerting** | Warnings, cautions and advisories rank conditions by urgency. FAA guidance calls for the “most urgent alert” first and for minimizing the effects of “false and nuisance alerts.” [FAA AC 25.1322-1](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25.1322-1.pdf) |
| **US Positive Train Control (PTC)** | Under 49 CFR Part 236 Subpart I, PTC enforces speed and movement restrictions. It can stop a train before a stop signal or an improperly lined switch. [FRA, “automatically controlling train speeds and movements”](https://railroads.fra.dot.gov/train-control/ptc/ptc-system-information) |
| **European Train Control System (ETCS)** | ETCS supervises speed and position. It predicts stopping distance from train braking dynamics and track conditions. It can “command the intervention of the braking system.” [European Union Agency for Railways, ETCS braking curves](https://www.era.europa.eu/domains/european-rail-traffic-management-system/braking-curves) |
| **Dead-man control and vigilance alerter** | A dead-man control checks continued contact. An alerter checks for a timely response. Either can trigger a “penalty brake application.” [49 CFR § 238.237](https://www.ecfr.gov/current/title-49/subtitle-B/chapter-II/part-238/subpart-C/section-238.237) |

## 2. Failure modes it was built for

- **Flight envelope.** Excessive control input can drive the aircraft toward a stall or excessive bank. In AF447, the BEA identified “Inappropriate control inputs that destabilized the flight path.” [BEA final report](https://bea.aero/fileadmin/documents/docspa/2009/f-cp090601.en/pdf/f-cp090601.en.pdf)
- **TCAS.** A crew may follow a conflicting clearance, respond too late or maneuver in the opposite sense. [EUROCONTROL, “must never manoeuvre opposite to an RA”](https://www.eurocontrol.int/sites/default/files/2025-09/eurocontrol-safety-acas-guide-5-0.pdf)
- **Autopilot and modes.** A crew may miss an authority limit or believe automation still controls a variable. Sarter and Woods studied the demand to “track which mode the automation is in.” Asiana 214 illustrates the “unintended deactivation of automatic airspeed control.” [Sarter and Woods](https://journals.sagepub.com/doi/pdf/10.1518/001872095779049516), [NTSB report](https://www.ntsb.gov/investigations/accidentreports/reports/aar1401.pdf), [FAA guidance, “unaware of the potential hazard”](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25_1329-1C_CHG2.pdf)
- **Crew alerting.** A crew may miss an urgent condition amid competing or repeated alerts. [FAA, “potential source of distraction”](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25.1322-1.pdf)
- **PTC and ETCS.** PTC covers missed stops, overspeed, work-zone incursions and improperly lined switches. ETCS braking supervision covers excess speed and braking too late to stay within the allowed distance. [FRA, “Incursion into an established work zone”](https://railroads.fra.dot.gov/train-control/ptc/ptc-system-information), [ERA, “allowed speed and distance limits”](https://www.era.europa.eu/domains/european-rail-traffic-management-system/braking-curves)
- **Vigilance.** A fatigued or incapacitated operator may stop responding. An NTSB investigation found crew members “were fatigued and had fallen asleep.” [NTSB investigation](https://www.ntsb.gov/investigations/pages/DCA14FR011.aspx)

## 3. Transfer to an LLM agent

These are design inferences. With passive reads, the agent can leave the layer without a fresh observation by skipping a read. A timer can detect that gap and trigger a predefined fallback. The actual plant’s telemetry and fallback coverage are **UNVERIFIED**. [NASA runtime assurance guidance, “trusted inputs” and “alternative or backup function”](https://ntrs.nasa.gov/api/citations/20220015734/downloads/tm-rta-guidance.pdf?attachment=true)

| Mechanism | Transfer |
|---|---|
| Flight envelope | **Partly.** Enforce limits on observable state. Predictive protection also needs a plant model. Use an explicit degraded mode when required reads become stale. |
| TCAS | **Partly.** Enforce precedence among trusted hazard signals already in the reads. Generating coordinated advisories requires traffic data and coordination. |
| Autopilot authority and modes | **Partly.** Cap the agent’s command authority and report the layer’s own mode. A plant-side mode change needs readback. |
| Crew alerting | **Yes.** Return severity, reason, active mode and action taken in a structured reply. Enforce hard limits even if the agent ignores the reply. |
| PTC | **Partly.** Block movement or command braking if position, speed and authoritative restrictions are visible and fresh. |
| ETCS | **Partly.** Predictive braking also needs a conservative stopping model and a brake command the layer can issue. |
| Dead-man and vigilance | **Partly.** A watchdog can detect silence or stale reads and take over. A valid heartbeat proves only that a reply arrived. |

## 4. What does NOT transfer

- **Physical alerting and fatigue cues.** Cockpit alerts are designed around human senses. The API agent receives tool results. Treat its acknowledgement as receipt. Reliable recovery after an alert is **UNVERIFIED**. [FAA, “one of the two senses”](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25.1322-1.pdf), [Anthropic, “send a `tool_result` block”](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls)
- **Telemetry can carry instructions.** If a read includes free text, embedded instructions can steer the model’s tool use. Keep safety decisions on typed fields and deterministic rules. [InjecAgent, “malicious instructions are embedded within the content”](https://arxiv.org/abs/2403.02691)

## 5. Top 3 to build in 6 hours

Use one simulated rail plant. These are proposed acceptance checks. Results are **UNVERIFIED**.

1. **Predictive stop guard.** Replace unsafe drive commands with braking before the simulated stop boundary. Check zero boundary crossings in 100 seeded, recoverable runs and zero interventions in 20 safe runs.
2. **Priority and mode enforcement.** Give the guard actuator authority during a hazard. Return the active mode and intervention reason. In 20 conflicting-command trials, check that zero lower-priority commands reach the actuator and every intervention reports the correct mode.
3. **Stale-read watchdog.** Trigger the simulated brake when the last usable read expires, even while commands keep arriving. In 20 dropped-read trials, check that braking starts within one simulation tick of expiry.