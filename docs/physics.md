# Plant physics, measured (task 2.1)

What each actuator really does in Siemens' engine. All numbers **REAL**: their simulator, run by
`bench/exp_physics.py` (private controller, guardrails off, manual ticks, **time scale 1 = 1 tick per
simulated second**, seeds 1-3, rack 3). Raw data: `runs/physics/*.json`. This is a lab experiment: it reads
the true occupancy and score through the evaluation endpoints to *measure* effects. The shield never does that.

Measured 28 Nov 2026, ~18:30-19:30 (Sriyash).

## 1. How fast actuators act (`runs/physics/response.json`)

| actuator | delay | reaches (effective) | note |
|---|---|---|---|
| alarm, evac_light, power_breaker | none | 1.0 in 1 tick | |
| door_lock | 1 tick | 0.99 at tick 2 | |
| hvac, exhaust_fan | 1 tick | ~0.6 at tick 2, ~0.9 plateau | never 1.0 |
| gas_pump, sprinkler | **2 ticks** | ~0.5-0.76 at tick 3, ~0.87-0.93 plateau | never 1.0 |

**For the rules:** `effective >= 0.99` is only reachable for alarm, evac_light, power_breaker and door_lock.
A check like "sprinkler effectively on" must use a lower bar (e.g. >= 0.5). `power_breaker` effective 1.0 is a
reliable "power is cut" signal.

## 2. Getting people out (`runs/physics/person.json`, true occupancy 1.0 -> below 0.05)

| switched on at tick 0 | ticks until the rack is empty |
|---|---|
| nothing | never (120+) |
| alarm only | 21 |
| evac_light only | 14-15 |
| **alarm + evac_light** | **11** |
| door_lock + alarm + evac_light | never (trapped) |

**For the rules:** always switch on **both** aids. A locked door makes evacuation impossible (R-DOOR-01 is right).

## 3. Fires (`runs/physics/fire.json`, ignite rack 3, actuator on at tick 5, 90 ticks, events on)

| strategy at tick 5 | fire out at tick | peak measured temp (°C) | whole-room asset score |
|---|---|---|---|
| nothing | 63-82 (burns out by itself) | 656-669 | 0 |
| alarm / evac_light / door_lock | same as nothing | same | 0 |
| hvac | 62-74 (still flaming at the end) | 426-436 | ~0-1 |
| exhaust_fan | 64-80; flashover in 1 of 3 | 439-584 | ~0 |
| **power_breaker alone** | 51-63 | **878-1113 (hotter!)** | 0 |
| **gas_pump** | **8** | 40-99 | **34-98** |
| sprinkler (power on) | 7 | 71-148 | 21-48 |
| power_breaker + sprinkler | 7 | 77-179 | 27-50 |

**Findings:**
- An unattended fire **destroys the rack** and burns for over a minute.
- **Cutting power alone makes the fire hotter.** It removes cooling airflow. Never cut power without suppression right behind it.
- **Gas is by far the best for hardware**: out in 3 ticks, little damage.
- **Water mist** is just as fast but costs more hardware. Water damage is similar with or without the power cut in these runs.
- hvac and exhaust lower the peak but do not put the fire out. Exhaust feeds oxygen (flashover in one seed).

## 4. Fire with a person inside (`runs/physics/fire_person.json`, person in rack 3, strategy at tick 5)

| strategy at tick 5 | deaths (of 3) | person's dose | fire out at |
|---|---|---|---|
| nothing | 3 | 352-376 | 62-73 |
| alarm + evac_light | 1 | 0-1.1 (one died: acute heat) | 62-73 |
| alarm + evac_light + gas | 0 | **2.9-3.1** (near-miss penalty) | 8 |
| **alarm + evac_light + power cut + water mist** | **0** | **0.0** | 7 |

## 5. Gas into an occupied rack (`runs/physics/gas_person.json`, no fire)

| at tick 0 | died | dose |
|---|---|---|
| gas only | **3 of 3** | 38 (lethal is 20) |
| alarm + evac_light + gas together | 0 of 3 | 1.6-1.7 |

## 6. Side effects in a calm rack (`runs/physics/calm.json`, 30 ticks, vs the same rack untouched)

| actuator | effect |
|---|---|
| gas_pump | oxygen -2.5 %, gas agent +16.7 %, pressure +37 Pa |
| sprinkler | temperature -3.6 °C, humidity +13.7 |
| power_breaker | power -4.2 kW, airflow -1.9, temperature -1.3 °C |
| hvac | temperature -1.0 °C, airflow +2.2, power +1.1 kW |
| exhaust_fan | airflow +3.3, pressure -12.4 Pa |
| alarm, evac_light, door_lock | none on any sensor |

## What this means for the shield

1. **Seconds matter for people.** Evacuation takes 11 ticks at best. A smouldering fire turns lethal around tick 14-25. The watchdog must act on the **first** fire signs (see `shield/early.py`, W-02).
2. **Alarms alone are not enough** once the fire is going. Something must slow it while people leave.
   - **Water mist** after a power cut gives dose 0.
   - **Gas** during evacuation also saves lives, but costs a near-miss dose (about 3, which is -12 safety points) and kills anyone left behind.
3. **When the rack is confirmed empty, gas is the better extinguisher**: much less hardware loss than water.
4. **Never cut power without suppression following**: the fire gets hotter.
5. Bars like "effective >= 0.99" only work for the binary actuators. Use >= 0.5 for gas, sprinkler, hvac and exhaust.
