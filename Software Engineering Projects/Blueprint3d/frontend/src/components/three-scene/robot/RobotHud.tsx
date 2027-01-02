import { useRef, type PointerEvent } from 'react';
import { Icon } from '../../shared/Icon';
import { stick } from './input';
/** Battery count, and a thumb stick and jump button for touch screens. */
export function RobotHud({ found, total, touch, onRestart }: { found: number; total: number; touch: boolean; onRestart: () => void }) {
  const knob = useRef<HTMLSpanElement>(null);
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
    const r = e.currentTarget.getBoundingClientRect(), half = r.width / 2, x = (e.clientX - r.left - half) / half, y = (e.clientY - r.top - half) / half, k = Math.max(1, Math.hypot(x, y));
    stick.x = x / k; stick.y = -y / k;
    if (knob.current) knob.current.style.transform = `translate(${x / k * half * .6}px,${y / k * half * .6}px)`;
  };
  const release = () => { stick.x = stick.y = 0; if (knob.current) knob.current.style.transform = ''; };
  const done = total > 0 && found >= total;
  return <>
    {total > 0 && <div className="robot-score" role="status"><span className="robot-score__cells" aria-hidden="true">{Array.from({ length: total }, (_, i) => <i key={i} className={i < found ? 'is-found' : ''}/>)}</span><span>{done ? 'All batteries found' : `${found} of ${total} batteries`}</span>{done && <button onClick={onRestart}>Play again</button>}</div>}
    {touch && <><div className="robot-stick" aria-label="Move the robot" role="group" onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId); move(e); }} onPointerMove={move} onPointerUp={release} onPointerCancel={release}><span ref={knob}/></div>
      <button className="robot-jump" aria-label="Jump" onPointerDown={() => { stick.jump = true; }}><Icon name="arrow" size={22}/></button></>}
  </>;
}
