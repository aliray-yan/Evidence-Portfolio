import { render, screen, act } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { PeopleBoxes, momentAt, peopleAt, pictureArea } from './PeopleBoxes';
import type { CaseEvent, PeopleReport } from './types';

afterEach(() => vi.unstubAllGlobals());
const person = (id: number) => ({ id, score: 0.9, xyxy: [0.1, 0.2, 0.4, 0.9] as [number, number, number, number] });
const report: PeopleReport = {
  sample_hz: 5,
  frames: [
    { seconds: 5, people: [person(1)] },
    { seconds: 5.2, people: [person(1), person(2)] },
  ],
};
const events = [
  { kind: 'visual', start: 5, end: 10 },
  { kind: 'visual_exchange', start: 9, end: 12 },
  { kind: 'object', start: 20, end: 21 },
] as CaseEvent[];

test('boxes come from the closest sampled frame and never from an unsampled part of the video', () => {
  expect(peopleAt(report, 5.05)).toHaveLength(1);
  expect(peopleAt(report, 5.19)).toHaveLength(2);
  expect(peopleAt(report, 6)).toEqual([]);
  expect(peopleAt(undefined, 5)).toEqual([]);
  expect(peopleAt({ frames: [] }, 5)).toEqual([]);
});

test('colour follows the flagged event, with a fight taking priority', () => {
  expect(momentAt(events, 6)).toBe('fight');
  expect(momentAt(events, 9.5)).toBe('fight');
  expect(momentAt(events, 11)).toBe('exchange');
  expect(momentAt(events, 20.5)).toBe('nearby');
  expect(momentAt(undefined, 1)).toBe('nearby');
});

test('boxes line up with the picture inside a player that adds bars', () => {
  expect(pictureArea(800, 400, 720, 1280)).toEqual({ left: 287.5, top: 0, width: 225, height: 400 });
  expect(pictureArea(800, 400, 1600, 400)).toEqual({ left: 0, top: 100, width: 800, height: 200 });
  expect(pictureArea(800, 400, 0, 0)).toBeNull();
});

test('people are boxed and captioned for the current moment, then disappear', () => {
  let tick: FrameRequestCallback = () => {};
  vi.stubGlobal('requestAnimationFrame', (f: FrameRequestCallback) => ((tick = f), 1));
  vi.stubGlobal('cancelAnimationFrame', () => {});
  const video = { currentTime: 5.2, clientWidth: 640, clientHeight: 360, videoWidth: 640, videoHeight: 360 };
  render(<PeopleBoxes video={{ current: video as HTMLVideoElement }} report={report} events={events} />);
  act(() => tick(0));
  expect(screen.getAllByText('Person')).toHaveLength(2);
  expect(screen.getByText('Possible fight · needs review')).toBeTruthy();
  video.currentTime = 15;
  act(() => tick(0));
  expect(screen.queryByText('Person')).toBeNull();
});
