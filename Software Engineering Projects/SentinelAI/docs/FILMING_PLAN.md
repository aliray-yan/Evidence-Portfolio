# Filming plan: teaching the app what a handover is

The app needs phone videos like the ones it will watch. Research videos were not enough: see
[the failed second check](../evaluation/visual-training/second-check-protocol-20261225.md).

**Before you film:** everyone in the videos must agree to it. The videos stay on this laptop and are not sent anywhere.

**How to film each video**

- Use the normal phone camera, sideways, standing still on something.
- Stand about 2 metres away, with both people visible from head to knees.
- Do the action 10 times, with about 5 seconds of standing normally in between. Each video takes about one minute.
- Do **only** that action in the video. That way the file name says what is in it.

**The six videos in one set**

| File name | What to do 10 times |
|---|---|
| `1-items` | Pass a normal item: bottle, phone, book, keys. Change the item and who gives it |
| `2-money` | Pass banknotes, some flat and some folded |
| `3-handshake` | Shake hands, with nothing in the hand |
| `4-empty-hands` | Reach out, wave, point, high-five or touch a shoulder. Nothing is passed |
| `5-own-item` | Each person holds or uses their own item: drinks, checks a phone, puts something in a pocket |
| `6-punches` | Pretend punches and kicks |

**The sets**

- **Set A** is done (25 December). It taught the model one pair of people in one room, which was not enough: [result](../evaluation/visual-training/phone-footage-protocol-20261225.md).
- **Set C** is for more teaching. The most useful videos are `3-handshake` and `1-items` with **other pairs of people** and in another room or outdoors. Two or three pairs, about 30 seconds each, already help. Use a different item each time. Put them in `.local/filmed-clips/set-c`.
- **Set B** is for the test: all six videos with people who are in **no** other set, in a new room. Put it in `.local/filmed-clips/set-b`. It is not opened until the new model is finished.

Money videos are not needed for teaching any more: the app already finds money handovers, and it cannot recognise the note itself at 2 metres.
