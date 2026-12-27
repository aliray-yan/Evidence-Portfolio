# SentinelAI HCI progress

SentinelAI connects evidence submission, live monitoring and human review. Its human–computer interaction work is strongest where a user can verify what the software did: a contributor can see whether an upload arrived, and a supervisor can inspect the footage behind an alert before recording a decision. The current evidence comes from software tests and earlier individual device checks. A study involving representative users is still needed to measure usability in practice.

| HCI area | Implemented interaction | Potential benefit |
|---|---|---|
| Task and information design | Role-specific workspaces, filtered case queues and investigation tabs for evidence, notes and history | A contributor can submit evidence while a supervisor can find and review the relevant case. |
| Human–AI interaction | Pending-review labels, source timestamps, model scores, uncertainty, dismissal with rationale and evidence requests | Reviewers can question an interpretation and preserve their reasoning. |
| Temporal information visualization | Timeline navigation, timestamped live results, late-result labeling, replay and preservation of a selected interval | A reviewer can check the original moment when an alert arrives after playback. |
| Feedback and error recovery | Upload progress, processing stages, duplicate protection, reconnect controls, skipped samples and failure states | Users can see which action succeeded and what they can retry. |
| Accessibility and mobile interaction | Text risk labels, focus indicators, accessible controls, responsive investigation screens, camera permissions and an existing-video picker | More people can perform core tasks with their preferred device or input method. |
| Privacy, consent and collaboration | Recording notice, role-restricted clear evidence, explicit preservation, assignment, decision history and audited access | Participants can understand recording state and authorized staff can trace a review decision. |

## Evidence and limits

- On 24 November one project member completed the interpretation part of a guided desktop exercise. They found both privacy views too blurred for a decision. After viewing the video on the laptop they described a visible handover and could not establish its purpose. The case page now offers authorized reviewers the original still explicitly saved with the finding. A browser test verified opening, image decoding, source timestamp and closing. [Exercise, participant feedback and limits](DESKTOP_REVIEW_TEST.md)

- The [editable assignment](<SentinelAI HCI Assignment.docx>) describes the tradeoffs in student-facing language. Its ten-minute example comes from two local browsers using the installed models. Playback advanced 600.113 seconds, and the exchange detector scored 412.373 unique source seconds. A keyboard user could open the interval list. The scoped automated accessibility check, replay and explicit preservation passed. [Measured run](../evaluation/streaming/coverage-review-20261123.json)

- The 23 November browser regression run passed 14 workflows, including automated accessibility checks, submission, role boundaries, review, protected exports, camera capture and live viewing. The opt-in ten-minute benchmark was skipped in that suite and passed in a separate run. The accessibility checks cover selected sign-in, dashboard, investigation, administrative and mobile-width states. Testing with people who use assistive technology remains open. [Browser checks](../e2e/accessibility.spec.ts)
- In a 90-second local live test, the viewer replayed and preserved the same exchange finding. All 72 sampled timestamps from nine alerts matched viewer callbacks. Those alerts came from one repeated clip. Only 53.999 seconds of footage had a complete exchange score. Smooth playback and analysis coverage need separate explanations. [Measured run](../evaluation/streaming/emaro-expiry-20261121.json)
- The live investigation now lists scored and currently unscored source intervals over the most recent minute of decoded video. A keyboard-accessible disclosure exposes the timestamps in text. The labels describe whether a score exists, independent of whether the score raised an alert.
- Earlier physical Android file upload and short recording checks were completed. Continuous Android publishing, reconnection after Wi-Fi loss and sustained phone performance still require the final device test. [Live verification](LIVE_VERIFICATION.md)

- On 22 December a browser test completed a review with the keyboard alone. It exposed two faults that also affect mouse users: saving a note returned the video to the start, and switching between the clear and protected copies lost the moment being examined. Both were corrected, together with event names on timestamp buttons, an announcement when the video moves, separate page titles and keyboard control of the phone menu. The test simulates keystrokes. It does not show how quickly a person can work or how the announcements sound in a screen reader. [Keyboard test](../e2e/keyboard-review.spec.ts)

## Drawbacks, improvements and remaining tasks

| Drawback | Improvement and verification |
|---|---|
| A numeric score or the word “bribery” can influence a reviewer before they examine the evidence. Ordinary transfers may be legitimate. | Keep the pending-review label and source footage prominent. Ask reviewers to explain what they observed and what the system inferred. Measure mistaken interpretations. |
| Continuous video can conceal skipped analysis. A user can mistake “no alert” for “no event.” | The live page now shows scored time and the corresponding unscored source intervals. Test whether a supervisor can correctly identify an unassessed moment and a late alert. |
| Technical timings, event types and queues compete for attention during an investigation. | Observe supervisors locating the relevant frame, dismissing a false positive and escalating a review. Record completion, time, errors and requests for help. |
| Automated checks do not measure screen-reader comprehension, keyboard efficiency or practical small-screen use. | Run the core tasks with a screen reader, keyboard only, enlarged text and a real Android phone. Record focus, announcement and layout failures. |
| A consent checkbox records an action but cannot establish whether the person understood access and retention. | Ask contributors to explain who can see the clear feed, when recording stops and what preserving an interval does. Revise the notice where they misunderstand it. |
| Performance and field accuracy vary with camera position, subject size and laptop load. | Test camera-separated recordings, measure missed transfers and false alerts, and test a sustained physical phone session last. |

For a formative study, use staged footage and synthetic accounts. Include contributors and reviewers, and include assistive-technology users for accessibility tasks. Give participants tasks without coaching, record task completion and critical mistakes, and ask what they thought happened before explaining the interface. Review time saved, trust, workload and reduced decision errors remain potential benefits until measured against a baseline.
## What the second reviewer found on 25 November

A second participant signed in with help and reported reaching the case queue. After seeing the blurred video, they deferred judgment. They also saw a conversion warning even though the playable privacy copy had already been created. After separately watching the clear staged trial, they interpreted the visible handover as an ordinary exchange and reported seeing neither money nor an envelope. We did not receive a timestamp or measure completion time. The later comparison was assisted. The source recording has its own clock and cannot establish anyone’s intent.

The exercise led to two changes. Successful processing clears an old failure message. On the practice workstation, an authorized reviewer can explicitly open the credited, clear research trial alongside the protected case video. A browser check verified that both play and that anonymous and citizen access to the research endpoint is denied. Only the local practice case offers this comparison. The other outstanding HCI checks include independent timestamp navigation and use with assistive technology. [Participant protocol and findings](DESKTOP_REVIEW_TEST.md)
