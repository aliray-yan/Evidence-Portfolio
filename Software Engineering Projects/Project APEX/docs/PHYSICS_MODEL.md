# Vehicle model

## Changes in four-wheel-0.3 (build 0.3.0)

The rest of this document describes `four-wheel-0.2`. It still applies except for the points here.

- **Slopes.** Each ground hit supplies a surface normal n. Suspension distance is `vertical distance × n.y`, its speed is the hardpoint velocity along n, and support acts along n. Tyre forces act in the contact plane. Pitch and roll keep the small-angle limits (±0.45 rad), so this suits gentle hills and banking, not steep ramps.
- **Downforce** acts along the car's own down direction instead of world down.
- **Brake hold** removes motion along the ground only, so spring loads stay correct on a hill.
- **Reverse gear.** Ratio 3.0, limited to 5000 RPM, reported as gear −1. It engages only below 1.5 m/s of forward or backward speed.
- **Driving aids.** Idealized ABS and traction control cap wheel torque at `0.95 × R × sqrt(limit² − lateral force²)`, with a floor of 30% of the grip limit. ABS acts above 2 m/s. Real systems pulse and react late; these do not.
- **Barrier contact.** The chassis is a 1.9 × 0.5 × 4.0 m box checked against barrier shapes every substep. Overlaps are pushed out horizontally. Each contact applies an impulse with restitution 0.2 and scraping friction up to 0.4 of it, changing velocity and yaw rate. There is no damage, rollover, or contact with the ground by the body.
- **Steering rate** depends on the control: 2.5/s for buttons, keyboard and self-centring, 6/s for the slider and tilt. Engine tests that step the model directly use 2/s.
- **Recovery** puts the car on the centreline at rest, voids the lap and is counted in telemetry. Tyre wear and temperatures are kept.

# Original model: four-wheel-0.2

Build 0.2.0 runs a custom four-wheel approximation at 60 Hz with four fixed 1/240 s integration substeps. Rendering and the 20 Hz sender are separate. State evolves only from controls and forces; no racing dataset, random fluctuations or scripted user telemetry is used. Fixed-input trajectories are repeatable on the same engine/build/platform within 1e-6 m in the checked scenario. Execution timings and wall-clock receive timestamps are intentionally nondeterministic.

This is an educational model. Parameters are original tuning choices rather than calibrated racing-car measurements. The previously installed `bicycle-0.1` model remains identified in its old recordings; schema 1.0 data is never relabeled as the new physics.

## State and modules

`dynamics.gd` owns position, linear velocity, heading/yaw rate, small pitch/roll angles and rates, and the integer tick clock. Mass is 720 kg; wheelbase 2.8 m; track width 1.7 m. Approximate pitch/yaw/roll inertias are 900/1100/350 kg·m². Forward is local −Z, right is +X, up is +Y. Positive heading, yaw rate and steering turn right (negative world-Y rotation). Speed is horizontal velocity magnitude, so sliding affects speed without forcing velocity to align with heading.

Separate modules implement `inputs.gd`, `suspension.gd`, `tyre.gd`, `components.gd`, `powertrain.gd`, `track.gd`, and `laps.gd`. Applied throttle/brake clamp to 0..1 and steering to ±1. Input rates are 3/s throttle, 6/s brake, 2/s steering, with a 0.04 steering dead zone. Sampling records the applied values at simulation time.

## Contact and suspension

Gameplay casts four vertical rays each substep from transformed chassis hardpoints (X=±0.85 m, Z=±1.4 m) against actual Godot StaticBody3D ground, road and curb boxes. Ray reach is 0.75 m. Missing hits or normals with Y<0.7 produce no support. Hits provide surface classification. Physics uses the hit height with a vertical support approximation, suited to this flat circuit. The deterministic component tests use a flat analytical provider; the lap test uses the actual gameplay scene and engine raycasts.

Wheel radius R=0.33 m, suspension rest length L=0.42 m, compression travel 0.24 m, spring k=40,000 N/m, damper c=3,000 N·s/m. At a hit distance d:

```
compression = clamp(L + R − d, 0, 0.24)
normal_load = clamp(k × compression − c × hardpoint_vertical_speed, 0, 16000)
```

No contact means zero compression and normal load. Support acts at each chassis hardpoint; tyre forces act at each contact point, so pitch/roll and lateral/longitudinal load transfer emerge from force moments. No separate unsprung-mass oscillator is modeled. The body settles at about 0.706 m above a flat surface. The visual wheels follow modeled compression and front steering; they are no longer only decorative fixed wheel positions.

## Wheels, drivetrain and braking

Each wheel has independent angular speed ω and inertia I=1.4 kg·m². Rear-wheel drive splits an estimated engine torque equally between the rear wheels. Gear ratios are [3.2,2.3,1.8,1.45,1.2,1.0], final drive 3.7 and efficiency 0.9. Engine torque is `270 × [1 − 0.3 × ((RPM − 7500)/7500)²]` N·m. RPM follows the rear-wheel average through the ratios with a 12/s first-order response, bounded to 1100..14000. This approximates clutch coupling and inertia; there is no independent combustion/clutch model.

The automatic gearbox shifts up above 11,000 RPM and down below 4,200 RPM, with a 0.25 s torque cut; the rev limiter cuts torque above 13,700 RPM. Front brakes request up to 1000 N·m each and rear brakes 700 N·m each. Temperature-dependent fade reduces these torques. The applied brake torque cannot reverse wheel rotation in one step. A static brake hold removes residual horizontal velocity below 0.12 m/s with four contacts, brake >0.1 and throttle <0.01. Reverse gear is not implemented.

## Slip and combined tyre forces

Velocity at each contact includes chassis translation and angular motion. Front steering angle is `normalized_steering × 0.5 / (1 + speed/32)`. Longitudinal speed u and rightward lateral speed v are projected into each steered wheel frame.

The longitudinal solver applies drive and brake torques to obtain trial ω, then uses an implicit wheel-inertia response to avoid unstable explicit slip oscillation at low speed:

```
V = max(2, |u|, |trial_omega × R|)
C = 10 × normal_load
Fx_trial = C × (trial_omega × R − u) / (V + C × dt × R² / I)
alpha = atan2(v, max(|u|, 2))
Fy_trial = −mu × normal_load × tanh(7 × alpha)
(Fx, Fy) = limit_vector_length((Fx_trial, Fy_trial), mu × normal_load)
omega_next = trial_omega − Fx × R × dt / I
slip_ratio = (omega_next × R − u) / max(|u|, 2)
```

Angular speed is limited to ±600 rad/s and reported slip ratio to ±100. The low-speed denominator is a regularization, not a measured slip model. Combined longitudinal/lateral force obeys a friction circle. Surface coefficients are asphalt 1.30, curb 1.05, grass 0.50 and air 0. Effective mu multiplies surface coefficient, tyre temperature/wear grip and `clamp((max(load,100)/1800)^−0.08,0.7,1.2)`. Larger load increases total force sublinearly. These are approximate load-sensitive grip curves, without proprietary tyre data.

## Body forces and integration

Gravity is 9.81 m/s². Horizontal drag is `0.48 × speed²` N opposing horizontal velocity. Downforce is `min(12000,1.3 × speed²)` N acting at the centre of mass. Grounded-wheel rolling resistance opposes longitudinal speed with `clamp(30 × u,−24,24)` N per wheel.

The solver sums forces and contact moments, advances velocity then position (semi-implicit Euler), and advances angular rates/angles through approximate inertia. Angular damping coefficients are 700 pitch, 80 yaw, 500 roll N·m·s/rad. Pitch/roll use a small-angle approximation; angles beyond ±0.45 rad trigger a counted limit intervention, zero the pitch/roll rates and invalidate the lap. A vehicle outside finite position/velocity bounds stops physics and displays a diagnostic. There is no chassis collision response, rollover model, barrier solver or sloped-road validation.

## Component estimates

Ambient temperature is 22°C; tyres initialize at 35°C. Slip power is the absolute sum of longitudinal slip work and lateral scrub work. Brake power is applied brake torque times mean absolute angular speed for the substep. With speed in m/s:

```
dT_tyre/dt = [0.25 × slip_power − (18 + 1.5 × speed) × (T_tyre − 22)] / 18000
dT_brake/dt = [brake_power − (12 + 2 × speed) × (T_brake − 22)] / 5000
dWear/dt = slip_power / 80000000
thermal_grip = clamp(1 − |T_tyre − 80| × 0.003, 0.65, 1)
tyre_grip_multiplier = thermal_grip × (1 − 0.35 × wear)
brake_multiplier = clamp(1 − max(0,T_brake − 550)/750, 0.4, 1)
```

Tyre temperature stays within 22..180°C, brake temperature 22..1000°C and wear 0..1. These state estimates change grip/braking and are labeled as estimates in telemetry and the dashboard. Cooling and wear coefficients are uncalibrated educational approximations, without carcass/tread layers, pressure, brake material or ambient-weather models.

## Track, laps and diagnostics

The original irregular 128-segment loop retains its identifier and geometry. Centreline projection provides progress and on-track state (centre within 6 m). Lap completion requires ordered one-third and two-thirds gates followed by a forward start-line crossing. Reverse travel, implausible progress jumps and off-track travel invalidate the lap. Oscillating over the start line cannot award a lap. Lap/sector times use integer simulation microseconds, quantized to the executed 60 Hz tick; no crossing interpolation is claimed. Back to menus reset the lap clock and identity. Event counters track off-track entry, sector/lap crossing and entry into large yaw/sideslip (speed >5 m/s and |yaw rate|>1.8 rad/s or |sideslip|>0.75 rad).

The physics loop measures its own execution duration; render interval and cumulative slow-frame/physics-overrun counts are measured separately. The engine may execute up to eight physics ticks per rendered frame. Simulation time advances only for executed ticks; falling behind wall-clock does not change dt. These counters expose execution cost and frame delays, not exact scheduler backlog or end-to-end Wi-Fi latency.

Pause/focus loss releases controls and stops simulation time; the network continues flushing. Non-finite values never enter the sender. Four-wheel samples include full wheel/body/component state and cumulative events. See TELEMETRY_SCHEMA.md for bounds/provenance and TESTING.md for component, real-contact, transport and physical-phone evidence.

Godot API references: [direct-space ray queries](https://docs.godotengine.org/en/4.6/classes/class_physicsdirectspacestate3d.html) and [ray query parameters](https://docs.godotengine.org/en/4.6/classes/class_physicsrayqueryparameters3d.html). The custom force equations and parameters above are project approximations, not equations supplied by those API documents.
