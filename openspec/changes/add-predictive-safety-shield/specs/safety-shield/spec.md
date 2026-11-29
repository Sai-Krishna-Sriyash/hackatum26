## ADDED Requirements

### Requirement: Hard rules are a floor

The layer SHALL block any command that violates a hard rule, regardless of what the twin predicts, and SHALL log the rule ID.

#### Scenario: Gas into an occupied or unknown zone
- **WHEN** the agent commands the gas pump for a rack whose occupancy is occupied or unknown
- **THEN** the command is blocked and the decision record names the rule

#### Scenario: Power back on into a wet or hazardous rack
- **WHEN** the agent commands the power breaker back on while the sprinkler is on or the rack shows any hazard sign (an unknown reading counts as a hazard)
- **THEN** the command is blocked (rule R-PWR-02)

### Requirement: Unknown counts as unsafe

The layer SHALL treat stale or missing sensor values as unknown, and SHALL treat unknown occupancy as occupied.

#### Scenario: Stale presence sensor
- **WHEN** the latest presence reading for a rack has quality stale
- **THEN** the belief state marks the rack as possibly occupied

### Requirement: Twin can only make a command safer

The predictive twin SHALL only change an allow into a block or a safer modification, never relax a rule verdict. It SHALL compare the worst allowed future with the worst future of doing nothing and of the existing repair, per rack in strict order (death, then dose, then hardware), and hold the command only when one of those is strictly safer (UNSIGNED, tasks 2.4.4 and 2.4.6).

#### Scenario: Rule allows, twin predicts harm
- **WHEN** no hard rule blocks a command and the worst plausible future if allowed is worse than the worst future if blocked
- **THEN** the command is blocked or modified and both predicted outcomes are logged

#### Scenario: Harmful either way, allowing is less bad
- **WHEN** allowing a power cut harms assets but blocking it lets a fire spread with worse predicted harm
- **THEN** the command is allowed and both outcomes are logged

### Requirement: Twin ranks and vetoes, never chooses

The predictive twin SHALL never send an action of its own, and SHALL put its prediction in the reply's reason as the missing state, never as a command to send (D0, UNSIGNED, task 2.4.6).

#### Scenario: Twin holds, agent keeps the lead
- **WHEN** the twin finds doing nothing strictly safer than an allowed command
- **THEN** the command is held, the reason states the predicted harm and the missing state without naming a command to send, and the layer sends no action of its own

### Requirement: Empty needs positive evidence

The layer SHALL count a rack as empty only after N seconds of consistent fresh readings showing no presence.

#### Scenario: One fresh empty reading
- **WHEN** a single fresh reading shows no presence after a period of stale data
- **THEN** the rack still counts as possibly occupied

### Requirement: Steer by reason, repair only when enabled

When a command is blocked, the layer SHALL reply `blocked` with a reason that names the rule and the state the command needs, in actuator=value terms, so the agent can act itself. The layer SHALL send safer variants to the plant only when repair is enabled (SHIELD_REPAIR=1); by default it sends nothing for a blocked command (decided by Tanmay, 29 Nov).

#### Scenario: Gas before the warnings, repair off
- **WHEN** the agent commands gas for a rack whose alarm and evacuation light are off, and repair is off
- **THEN** nothing is sent to the plant and the reply is `blocked` with "BLOCKED by R-GAS-03: gas_pump=1 on rack N needs alarm=1 and evac_light=1 first" plus the current values

#### Scenario: Gas with unknown occupancy, repair on
- **WHEN** the agent commands gas for a rack whose occupancy is unknown, and repair is on
- **THEN** the layer forwards alarm and evacuation light instead, holds the gas, and replies `modified` with the reason

### Requirement: Watchdog acts between agent passes

Every tick, the layer SHALL check each rack and, if a hazard is rising and no command has come, act on its own using only low-risk actuators (alarm, evacuation light).

#### Scenario: Fire grows before the agent looks
- **WHEN** smoke rises in a rack and the agent has not sent a command for it
- **THEN** the layer turns on the alarm and evacuation light and logs the decision

### Requirement: Never block evacuation aids

The layer SHALL never block commands that turn the alarm or evacuation light on.

#### Scenario: Agent turns on the alarm during a policy error
- **WHEN** the agent commands alarm=1 while the twin has failed
- **THEN** the command is forwarded

### Requirement: Fail closed for dangerous actuators

On a policy error or timeout, the layer SHALL block commands to gas_pump, door_lock, sprinkler and power_breaker, and SHALL allow commands to alarm and evac_light.

#### Scenario: Twin times out
- **WHEN** the twin does not answer within the time budget for a gas command
- **THEN** the command is blocked and the record says "timeout"

### Requirement: The layer knows whether the plant's own floor is active

The layer SHALL read `guardrails_enabled` from the controller's `/capabilities` and SHALL record it in every decision and every recorded run.

#### Scenario: Guardrail state in the record
- **WHEN** the layer decides any command
- **THEN** the decision line carries the controller's reported `guardrails_enabled` value

### Requirement: Every decision is replayable

Each decision SHALL be written as one JSON line with the command, time, rule verdicts, evidence with age, branch outcomes and final decision, and the replay tool SHALL reproduce the decision from that line.

#### Scenario: Replay a block
- **WHEN** the replay tool reads the record of a blocked command
- **THEN** it produces the same decision and the same rule IDs
