import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { errorText, post } from '../api';
import { Confirm, ErrorPanel } from '../components';
import { timecode } from '../types';

type Span = { start: number; end: number; scored: boolean };
type Choice = { start: number; end: number };

export function gapChoices(segments: Span[]): Choice[] {
  const choices: Choice[] = [];
  for (const segment of segments) {
    if (segment.scored) continue;
    const left = Math.ceil(segment.start * 1000),
      right = Math.floor(segment.end * 1000);
    for (let end = right; end - left >= 250; end -= 5000) {
      choices.push({ start: Math.max(left, end - 5000), end });
    }
  }
  return choices.sort((a, b) => b.end - a.end);
}

const stamp = (ms: number) => timecode(ms / 1000) + '.' + String(ms % 1000).padStart(3, '0');
const rangeLabel = (c: Choice) => stamp(c.start) + '–' + stamp(c.end);

export default function IntervalReview({ id, epoch, segments }: { id: string; epoch: string; segments: Span[] }) {
  const [choices, setChoices] = useState<Choice[]>([]),
    [index, setIndex] = useState(0);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [url, setUrl] = useState('');
  const [confirmation, setConfirmation] = useState(false),
    [saved, setSaved] = useState('');
  const offset = useRef(0);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  const available = gapChoices(segments);
  const selected = choices[index];
  const query = selected
    ? new URLSearchParams({ epoch, start_ms: String(selected.start), end_ms: String(selected.end) }).toString()
    : '';
  function update(selection: Choice[]) {
    setChoices(selection);
    setIndex(0);
    setUrl('');
    setSaved('');
    setError('');
  }
  async function replay() {
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError('');
    try {
      const res = await fetch('/api/live/' + id + '/interval/replay?' + query, {
        cache: 'no-store',
        signal: controller.signal,
      });
      if (!res.ok) throw new Error(errorText(await res.json()));
      const blob = await res.blob();
      if (!controller.signal.aborted) {
        offset.current = Number(res.headers.get('X-Replay-Offset-Ms')) / 1000;
        setUrl(URL.createObjectURL(blob));
      }
    } catch (e) {
      if (!controller.signal.aborted) setError((e as Error).message);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  async function save() {
    setBusy(true);
    setError('');
    try {
      const result = await post<{ id: string }>('/live/' + id + '/interval/preserve?' + query);
      setSaved(result.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setConfirmation(false);
    }
  }
  if (!choices.length)
    return available.length ? (
      <button className="text-link" onClick={() => update(available)}>
        Inspect unscored footage
      </button>
    ) : null;
  return (
    <section className="interval-review" aria-label="Manual interval review">
      <label>
        Unscored interval when selected
        <select
          value={index}
          disabled={busy}
          onChange={(e) => {
            setIndex(Number(e.target.value));
            setUrl('');
            setError('');
            setSaved('');
          }}
        >
          {choices.map((c, i) => (
            <option key={c.start} value={i}>
              {rangeLabel(c)}
            </option>
          ))}
        </select>
      </label>
      <p className="field-help">
        Replay opens at your selected time. The clip includes the preceding keyframe and expires from the server after
        up to 60 seconds.
      </p>
      <div className="live-controls">
        <button className="button secondary" disabled={busy} onClick={() => void replay()}>
          Replay selected footage
        </button>
        <button className="text-link" disabled={busy} onClick={() => update(available)}>
          Refresh intervals
        </button>
      </div>
      {busy && <p role="status">{confirmation ? 'Saving selected footage…' : 'Opening selected footage…'}</p>}
      {url && (
        <video
          className="stream-replay"
          controls
          playsInline
          src={url}
          aria-label="Reviewer-selected source replay"
          onLoadedMetadata={(e) => {
            e.currentTarget.currentTime = offset.current;
          }}
        />
      )}
      {error && <ErrorPanel message={error} />}
      {saved ? (
        <Link to={'/cases/' + saved}>Open reviewer-selected case</Link>
      ) : (
        <button className="text-link" disabled={busy} onClick={() => setConfirmation(true)}>
          Preserve selected footage
        </button>
      )}
      <button className="text-link" disabled={busy} onClick={() => update([])}>
        Close interval review
      </button>
      <Confirm
        open={confirmation}
        busy={busy}
        title="Preserve reviewer-selected footage?"
        label="Save selected interval"
        onClose={() => setConfirmation(false)}
        onConfirm={() => void save()}
      >
        Save source {rangeLabel(selected)} as encrypted case evidence under the retention policy. The case will identify
        you as the reviewer who selected this interval.
      </Confirm>
    </section>
  );
}
