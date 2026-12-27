import { useEffect, useState } from 'react';
import { api } from '../api';
import { Notice, Panel } from '../components';
import { rtpDelta } from '../live';
import { timecode } from '../types';

export function StagedReference({ caseId }: { caseId: string }) {
  const [open, setOpen] = useState(false),
    [attempt, setAttempt] = useState(0);
  const [url, setUrl] = useState(''),
    [error, setError] = useState('');
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let objectUrl = '';
    setError('');
    setUrl('');
    void fetch('/api/practice-reference/' + encodeURIComponent(caseId), {
      signal: controller.signal,
      cache: 'no-store',
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error('The staged reference is unavailable. Check your reviewer session and retry.');
        const blob = await response.blob();
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob);
          setUrl(objectUrl);
        }
      })
      .catch((reason: Error) => {
        if (!controller.signal.aborted) setError(reason.message);
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [open, caseId, attempt]);
  return (
    <Panel title="Clear staged recording" className="section-gap">
      <div className="privacy-review-body">
        <p>
          For this practice case, EmaroLab’s research recording is available for comparison. It shows the full trial on
          its own timeline. Use the evidence player for case timestamps.
        </p>
        <button className="button secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Close staged recording' : 'View clear staged recording'}
        </button>
        {open &&
          (error ? (
            <div role="alert">
              {error}{' '}
              <button className="text-link" onClick={() => setAttempt(attempt + 1)}>
                Retry
              </button>
            </div>
          ) : url ? (
            <video
              src={url}
              controls
              playsInline
              className="stream-replay"
              aria-label="Clear staged research recording"
              onError={() => setError('This browser could not play the staged recording.')}
            />
          ) : (
            <p role="status">Opening research recording…</p>
          ))}
      </div>
    </Panel>
  );
}

type RecordData = {
  finding?: { kind?: string; snapshot_jpeg?: string; snapshot_rtp?: number };
  replay?: { start_rtp?: number; clock?: number; duration?: number };
};

export function PreservedFrame({ evidenceId }: { evidenceId: string }) {
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [frame, setFrame] = useState<{ jpeg: string; time: number | null } | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setError('');
    void api<RecordData>('/evidence/' + encodeURIComponent(evidenceId), {
      signal: controller.signal,
      cache: 'no-store',
    })
      .then((data) => {
        if (controller.signal.aborted) return;
        const f = data.finding,
          replay = data.replay;
        if (
          f?.kind !== 'visual_exchange' ||
          typeof f.snapshot_jpeg !== 'string' ||
          !f.snapshot_jpeg.startsWith('/9j/')
        ) {
          throw new Error('This finding has no saved JPEG frame.');
        }
        const seconds =
          f.snapshot_rtp != null && replay?.start_rtp != null && replay.clock === 90000
            ? rtpDelta(f.snapshot_rtp, replay.start_rtp) / 90000
            : null;
        const time =
          seconds != null && seconds >= 0 && replay?.duration != null && seconds <= replay.duration + 0.1
            ? Math.round(seconds * 1000)
            : null;
        setFrame({ jpeg: f.snapshot_jpeg, time });
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message || 'Could not load the saved frame.');
      });
    return () => controller.abort();
  }, [open, evidenceId, attempt]);
  function toggle() {
    setFrame(null);
    setError('');
    setOpen(!open);
  }
  return (
    <Panel title="Saved source frame" className="section-gap">
      <div className="privacy-review-body">
        <p>
          The live alert includes one original camera image. It may show faces or other identifying details. Access is
          recorded.
        </p>
        <button type="button" className="button secondary" aria-expanded={open} onClick={toggle}>
          {open ? 'Hide source frame' : 'Inspect saved source frame'}
        </button>
        {open &&
          (error ? (
            <>
              <Notice tone="warning">{error}</Notice>
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  setFrame(null);
                  setAttempt((n) => n + 1);
                }}
              >
                Retry source frame
              </button>
            </>
          ) : frame ? (
            <figure className="preserved-source-frame">
              <img
                alt="Original camera frame saved with this visual exchange alert"
                src={'data:image/jpeg;base64,' + frame.jpeg}
                onError={() => setError('The saved image could not be displayed.')}
              />
              <figcaption>
                {frame.time == null
                  ? 'Exact position in the clip unavailable'
                  : `${timecode(frame.time / 1000)}.${String(frame.time % 1000).padStart(3, '0')} in the saved clip`}{' '}
                · A single frame shows one moment. The movement before and after it may still be unclear.
              </figcaption>
            </figure>
          ) : (
            <p role="status">Loading the saved frame…</p>
          ))}
      </div>
    </Panel>
  );
}
