import { RefObject, useEffect, useState } from 'react';
import type { CaseEvent, PeopleReport } from './types';

export type Person = PeopleReport['frames'][number]['people'][number];
export type Moment = 'fight' | 'exchange' | 'nearby';

const captions: Record<Moment, string> = {
  fight: 'Possible fight · needs review',
  exchange: 'Possible exchange · needs review',
  nearby: 'Just before or after a flagged moment',
};

/** People from the closest sampled frame, or none when nothing was sampled near this moment. */
export function peopleAt(report: PeopleReport | undefined, seconds: number): Person[] {
  if (!report?.frames?.length || !report.sample_hz) return [];
  const limit = 0.75 / report.sample_hz;
  let best: PeopleReport['frames'][number] | undefined;
  for (const frame of report.frames) {
    if (!best || Math.abs(frame.seconds - seconds) < Math.abs(best.seconds - seconds)) best = frame;
  }
  return best && Math.abs(best.seconds - seconds) <= limit ? best.people : [];
}

export function momentAt(events: Pick<CaseEvent, 'kind' | 'start' | 'end'>[] | undefined, seconds: number): Moment {
  const active = (events || []).filter((e) => seconds >= e.start && seconds <= e.end).map((e) => e.kind);
  if (active.includes('visual')) return 'fight';
  return active.includes('visual_exchange') ? 'exchange' : 'nearby';
}

/** Where the picture sits inside a player that adds bars to keep the shape. */
export function pictureArea(width: number, height: number, videoWidth: number, videoHeight: number) {
  if (!width || !height || !videoWidth || !videoHeight) return null;
  const scale = Math.min(width / videoWidth, height / videoHeight);
  return {
    left: (width - videoWidth * scale) / 2,
    top: (height - videoHeight * scale) / 2,
    width: videoWidth * scale,
    height: videoHeight * scale,
  };
}

export function PeopleBoxes({
  video,
  report,
  events,
}: {
  video: RefObject<HTMLVideoElement | null>;
  report: PeopleReport;
  events?: CaseEvent[];
}) {
  const [seconds, setSeconds] = useState(0);
  const [area, setArea] = useState<ReturnType<typeof pictureArea>>(null);
  useEffect(() => {
    let handle = 0;
    const read = () => {
      const v = video.current;
      if (v) {
        setSeconds(v.currentTime);
        const next = pictureArea(v.clientWidth, v.clientHeight, v.videoWidth, v.videoHeight);
        setArea((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
      }
      handle = requestAnimationFrame(read);
    };
    handle = requestAnimationFrame(read);
    return () => cancelAnimationFrame(handle);
  }, [video]);
  const people = peopleAt(report, seconds);
  if (!area || !people.length) return null;
  const moment = momentAt(events, seconds);
  return (
    <div className={'people-boxes ' + moment} style={area} aria-hidden="true">
      <span className="people-caption">{captions[moment]}</span>
      {people.map((p) => (
        <div
          key={p.id}
          className={p.xyxy[1] < 0.08 ? 'person-box at-top' : 'person-box'}
          style={{
            left: `${p.xyxy[0] * 100}%`,
            top: `${p.xyxy[1] * 100}%`,
            width: `${(p.xyxy[2] - p.xyxy[0]) * 100}%`,
            height: `${(p.xyxy[3] - p.xyxy[1]) * 100}%`,
          }}
        >
          <span>Person</span>
        </div>
      ))}
    </div>
  );
}
