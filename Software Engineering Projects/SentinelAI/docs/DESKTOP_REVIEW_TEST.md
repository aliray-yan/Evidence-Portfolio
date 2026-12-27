# Desktop review exercise

This exercise uses a saved case from a staged EmaroLab handover streamed through SentinelAI on this laptop. The local reviewer examines the same protected case and the preserved model finding each time. No phone or microphone is needed. The original sixty-second live replay buffer is no longer involved.

## Participant steps

1. On the SentinelAI laptop, double-click `open-desktop-review.cmd` in the project folder. It starts the practice server if necessary and opens the saved case in the default browser. If the server is running, the [saved case](http://localhost:8032/cases/SA-26-9D154C8C) opens directly.
2. If the sign-in page appears, choose **Local demonstration**. In **Workspace role**, select **Ayesha · Demo reviewer · Supervisor / Internal affairs**. Click **Enter demonstration**. This account uses no password. If the dashboard opens, click the saved-case link again in the same browser.
3. Check that the case number is **SA-26-9D154C8C**. Use **Evidence player** to play the short privacy-protected clip. You may pause and replay it.
4. In **Event timeline**, find the entry containing **Possible Handover**. Click the time button beside it. Look at the video again and read the entry.
5. If the blur prevents interpretation, an authorized reviewer can open **Saved source frame → Inspect saved source frame**. It displays the original still that was explicitly preserved with the alert and records access. **Hide source frame** closes it. The regular video remains protected. For this research exercise, the separate staged source recording on this workstation is `.local/datasets/exchange/emaro/pair2-trial1.m4v`.
6. Write down the displayed timestamp, what you could see yourself, what remained uncertain, and what you would do next as the reviewer. Include any wording or control you found confusing. Stop if you get stuck and describe the last screen you reached. You can report your observations without saving a case decision.

If the browser says it cannot connect, reopen the launcher on this laptop. After signing out or restarting the laptop, repeat steps 1 and 2. If a link opens **Live cameras** or an expired replay, use the saved-case link above. The standard player shows a silent privacy copy. A participant who cannot distinguish the object can record that observation.

## Facilitator notes

The practice server binds to the loopback interface on port 8032. The launcher uses the isolated `.local/hci-saved-review` database, encryption key and media directory. Access checks, sign-in, review history and media authorization use the ordinary application. The project workspace retains the practice data across server restarts. The launcher requires that local data and the installed project runtime. The recordings and encryption key are excluded from version control.

Record whether the participant found the case, played the clip and reached the event timestamp. Ask which parts of their description came from the footage and which came from the alert. If steps were provided, mark the session **guided**. Record completion time only if actually measured. A project member's walkthrough is formative feedback. A later study should also include independent reviewers, contributors and people who use assistive technology. Keep observations anonymous and do not collect case material in feedback forms.

Source footage is EmaroLab human-to-human handovers, under the research terms and attribution recorded in the [exchange pilot](EXCHANGE_COVERAGE_PILOT.md). The model finding concerns possible visual transfer. Its score does not identify an exchanged object or establish intent.

## Guided participant observation on 24 November 2026

One project member tried the desktop exercise. The rolling replay had expired on their return, so the repeat used a saved case. They reported that the blurred video prevented a decision, then reported the same difficulty with the selective preview. The processing record showed full-frame fallback on 46 of 50 frames. After viewing the video on the laptop, the participant reported seeing something handed over. They could not distinguish an ordinary exchange from a bribe from the visible evidence. They supplied no independent timestamp, completion time or final case decision. The timestamp and successful playback documented by automation are separate engineering checks.

The application now exposes a reviewer-only, audited view of the explicitly preserved original frame and links ended sessions to their saved cases. In the verified walkthrough this finding started at 00:01 on the displayed timeline, and its original still mapped to 00:03.284 in the saved clip. The participant's observation describes their interpretation of the video. It does not establish whether the new still-image control alone resolved their difficulty. An independent, uncoached reviewer trial remains open.
## Independent desktop task on 25 November 2026

A second participant used the laptop after the facilitator opened the launcher and helped with demo sign-in. They reported starting in the case queue, seeing blurred video and leaving the decision pending. They also reported a media-conversion warning. The saved practice database confirmed that warning was stale. The job had completed and the protected video existed. The participant supplied no timestamp or elapsed time, so independent navigation to the flagged moment is unverified.

In a separate, assisted comparison the participant opened the full, clear EmaroLab trial on the laptop. They described a handover as an ordinary exchange and reported seeing neither cash nor an envelope. This is a participant interpretation. The object's identity, purpose and appearance in other recordings remain undetermined. No case decision was entered on the participant's behalf. Feedback from two participants now covers the difficulty of reasoning from blurred evidence. It does not establish population-level usability or model accuracy.

The saved practice case now offers **Clear staged recording → View clear staged recording** to signed-in supervisors and administrators. It opens the separately sourced silent research video on the trial's own clock. The case player retains the privacy-protected clip, and the saved source frame retains its separate provenance. The regular application has no practice-reference route. [Participant task card](DESKTOP_PARTICIPANT_CARD.md)
