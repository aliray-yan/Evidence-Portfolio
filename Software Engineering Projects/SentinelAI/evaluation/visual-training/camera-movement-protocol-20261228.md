# Camera movement and fight alerts: protocol

28 December 2026. Written after the development measurements and before any test video was measured.

## Question

Moving the phone seemed to cause false fight alerts. Can the app tell a reviewer that the camera was moving, without ever hiding or changing an alert?

## Development measurements

Installed fight model, alert level 0.92, five-second windows. Movement is the middle speed of the whole picture, in picture widths per second.

| Ordinary phone clips (CAP, 47 videos, no fights) | Windows | False fight alerts |
|---|---:|---:|
| under 0.01 | 12 | 1 (8%) |
| 0.01–0.03 | 198 | 34 (17%) |
| 0.03–0.06 | 118 | 32 (27%) |
| 0.06 and over | 24 | 12 (50%) |

| Movement added to steady set A windows | Nothing violent: alerts of 19 | Punches: alerts of 7 |
|---|---:|---:|
| none | 1 | 7 |
| hand-held wobble | 1 | 6 |
| panning, about 0.27 | 1 | 3 |
| a 1.5 s pick-up | 2 | 7 |
| picking up for the whole window, about 0.8 | 10 | 7 |

## Rule

`backend/camera_movement.py` follows corner points between neighbouring pictures, about ten a second, and fits one shift, turn and zoom to them. A window is marked when that whole-picture movement is at least **0.25 picture widths per second for at least 0.5 seconds in total**. Pictures where fewer than 40% of the points agree are not counted as movement, because people close to the camera cause that too.

The mark adds a sentence to the finding. The alert, its score and its place in the list stay the same.

## Test, not measured before

1. All 120 UT-Interaction clips, which come from fixed cameras and include 60 kicks, punches and pushes.
2. Twenty Cornell handover videos from fixed cameras: every fourth file starting at the third, the first twenty that last at least five seconds. Each is shown as it is, with a whole-window pick-up and with a 1.5-second pick-up, at 15 pictures a second, using new random movements.

## Marks, all required

| Mark | Needed |
|---|---|
| UT clips wrongly marked as moving | at most 2 of 120 |
| Cornell, camera still, wrongly marked | at most 1 of 20 |
| Cornell, whole-window pick-up, marked | at least 18 of 20 |
| Cornell, 1.5-second pick-up, marked | at least 17 of 20 |

**Change before any Cornell result was seen:** no Cornell file lasts five seconds, so the first run selected none. The first twenty readable files of at least two seconds are used instead, played forwards then backwards until five seconds are filled. The cameras are fixed, so this adds no camera movement. The UT result (0 of 120) was already known.

If any mark fails, the note is not added to the app. Added movement is simulated: it has no motion blur or rolling shutter, so a short phone check is still needed.

## Result: passed, added to the app

| Mark | Needed | Measured |
|---|---|---:|
| UT clips wrongly marked | at most 2 of 120 | 0 |
| Cornell, camera still, wrongly marked | at most 1 of 20 | 0 |
| Cornell, whole-window pick-up, marked | at least 18 of 20 | 20 |
| Cornell, 1.5-second pick-up, marked | at least 17 of 20 | 19 |

After the test, only the wording of the note and the way pictures reach the rule changed; the rule and its numbers did not. The 15 of 20 fight alerts on the still Cornell clips are not a false-alert rate, because clips were played backwards and repeated.

On the development clips the rule marks 5 of the 79 false fight alerts in everyday phone videos and none of 77 steady set A windows. Most false fight alerts are therefore not explained by fast movement. [Numbers](camera-movement-20261228.json)
