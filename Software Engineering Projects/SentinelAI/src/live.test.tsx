import { expect, test } from 'vitest';
import { rtpDelta, timing, boxesAt, coverageTimeline, pictureArea, type Finding } from './live';
import { gapChoices } from './pages/IntervalReview';
test('manual replay offers only bounded unscored intervals with source millisecond precision', () => {
  const choices = gapChoices([
    { start: 8.2552, end: 14.5, scored: false },
    { start: 14.5, end: 16, scored: true },
    { start: 16, end: 16.2, scored: false },
    { start: 16.2001, end: 17.3009, scored: false },
  ]);
  expect(choices).toEqual([
    { start: 16201, end: 17300 },
    { start: 9500, end: 14500 },
    { start: 8256, end: 9500 },
  ]);
});
test('coverage distinguishes scored source time, missed gaps and the pending tail', () => {
  const coverage = coverageTimeline(80, [
    [0, 3],
    [10, 25],
    [24, 27],
    [70, 76],
  ]);
  expect(coverage.start).toBe(20);
  expect(coverage.scoredSeconds).toBe(13);
  expect(coverage.segments.filter((s) => !s.scored)).toEqual([
    { start: 27, end: 70, scored: false },
    { start: 76, end: 80, scored: false },
  ]);
  expect(coverageTimeline(3, []).segments).toEqual([{ start: 0, end: 3, scored: false }]);
});
test('source-clock comparison survives 32-bit timestamp wrap', () => {
  expect(rtpDelta(100, 4294967200)).toBe(196);
  expect(timing({ start_rtp: 4294967200, end_rtp: 100 }, 0)).toBe('aligned');
  expect(timing({ start_rtp: 4294967200, end_rtp: 100 }, 101)).toBe('late');
  expect(timing({ start_rtp: 10, end_rtp: 20 })).toBe('unknown');
  expect(timing({ start_rtp: 10, end_rtp: 20 }, 9)).toBe('ahead');
});
test('only genuine exact-frame boxes can reach the overlay', () => {
  const r = { boxes: [{ rtp: 42, xyxy: [0.1, 0.2, 0.5, 0.8], label: 'detector observation' }] } as Finding;
  expect(boxesAt([r], 42)).toHaveLength(1);
  expect(boxesAt([r], 43)).toEqual([]);
  expect(boxesAt([r])).toEqual([]);
  expect(boxesAt([{ ...r, boxes: undefined }], 42)).toEqual([]);
});
test('boxes follow a sideways picture that is shown upright', () => {
  const portrait = { videoWidth: 360, videoHeight: 640 };
  expect(pictureArea({ clientWidth: 640, clientHeight: 360, ...portrait })).toEqual({
    left: 218.75,
    top: 0,
    width: 202.5,
    height: 360,
  });
  expect(pictureArea({ clientWidth: 360, clientHeight: 640, ...portrait }, 3)).toEqual({
    left: 0,
    top: 0,
    width: 640,
    height: 360,
  });
});
