import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, Camera, Radio, Square, Play } from 'lucide-react';
import CameraWall from './CameraWall';
import IntervalReview from './IntervalReview';
import { api, post, errorText } from '../api';
import {
  Confirm,
  Empty,
  ErrorPanel,
  Notice,
  PageTitle,
  Pagination,
  Panel,
  Skeleton,
  Unavailable,
  useResource,
} from '../components';
import { useApp } from '../main';
import { PublicConfig, dateTime, evidenceScore, timecode } from '../types';
import {
  LiveConnection,
  timing,
  boxesAt,
  pictureArea,
  coverageTimeline,
  findingLabel,
  type LiveSession,
  type Finding,
  type StreamStatus,
} from '../live';

export default function Live() {
  const { id } = useParams();
  return id ? <Detail key={id} id={id} /> : <Sessions />;
}

type SessionList = { items: LiveSession[]; total: number; limits: { cameras: number } };

function Sessions() {
  const { user } = useApp(),
    navigate = useNavigate();
  const [page, setPage] = useState(1),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [consent, setConsent] = useState(false);
  const { data: policy } = useResource<PublicConfig>('/public/config');
  const list = useResource<SessionList>('/live?page=' + page, 5000),
    // Active cameras are the newest sessions, so they stay on screen while older pages are open.
    newest = useResource<SessionList>(page === 1 ? null : '/live?page=1', 5000);
  const reviewer = ['admin', 'supervisor'].includes(user.role),
    active = ((page === 1 ? list : newest).data?.items ?? []).filter((s) => s.status === 'active').reverse();
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError('');
    try {
      const result = await post<{ id: string }>('/live', {
        title: form.get('title'),
        consent,
        clear_review_consent: form.get('clearReview') === 'on',
        test_recording: form.get('test') === 'on',
      });
      navigate('/live/' + result.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle title="Live cameras" description="Continuous video with timestamped, vision-only review indicators." />
      <Notice>
        <strong>Playback keeps moving.</strong> A short viewing buffer gives analysis time to catch up. Late findings
        appear separately with replay; they never label an unrelated frame.
      </Notice>
      {reviewer && active.length > 0 && <CameraWall sessions={active} />}
      <div className="live-list-layout">
        <Panel
          title="Camera sessions"
          action={
            <button className="text-link" onClick={list.reload}>
              Refresh
            </button>
          }
        >
          {list.error && <ErrorPanel message={list.error} retry={list.reload} />}{' '}
          {list.loading ? (
            <Skeleton />
          ) : list.data?.items.length ? (
            <>
              <div className="live-session-list">
                {list.data.items.map((s) => (
                  <Link className="live-session-row" key={s.id} to={'/live/' + s.id}>
                    <Radio size={20} />
                    <div>
                      <strong>{s.title}</strong>
                      <small>
                        {dateTime(s.created_at)}
                        {s.test_recording ? ' · Staged test' : ''}
                      </small>
                    </div>
                    <span>{s.status}</span>
                  </Link>
                ))}
              </div>
              <Pagination page={page} total={list.data.total} size={20} onChange={setPage} />
            </>
          ) : (
            <Empty title="No camera sessions">
              Create a session on your phone, then open it on the reviewer’s computer.
            </Empty>
          )}
        </Panel>
        {user.role !== 'responder' && (
          <Panel title="Connect a phone camera">
            <form className="live-form" onSubmit={create}>
              <label>
                Session title
                <input
                  name="title"
                  minLength={5}
                  maxLength={140}
                  required
                  placeholder="A neutral name for this camera session"
                />
              </label>
              <label className="consent">
                <input type="checkbox" name="test" defaultChecked />
                <span>This is a staged test.</span>
              </label>
              <label className="consent">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                <span>
                  I have informed consent and authorization to record. Supervisors and admins may view clear video.
                  Original replay stays in a rolling memory buffer for up to 60 seconds. Explicitly preserved evidence
                  follows the retention policy.
                </span>
              </label>
              {policy?.clear_review && (
                <label className="consent">
                  <input type="checkbox" name="clearReview" defaultChecked />
                  <span>
                    I authorize clear originals of explicitly saved intervals for supervisor and administrator review
                    under the case retention policy.
                  </span>
                </label>
              )}
              <p className="field-help">
                Up to {list.data?.limits.cameras ?? 2} phones can stream at once. Create a separate session on each
                phone and give it a name you will recognise. Keep the phone unlocked, this page visible, and all devices
                on the same Wi-Fi. Sessions end after 30 minutes.
              </p>
              {error && <ErrorPanel message={error} />}
              <button className="button" disabled={!consent || busy}>
                <Camera size={17} />
                {busy ? 'Creating…' : 'Create camera session'}
              </button>
            </form>
          </Panel>
        )}
      </div>
    </>
  );
}

function Detail({ id }: { id: string }) {
  const { user } = useApp();
  const resource = useResource<LiveSession>('/live/' + id, 3000),
    stream = useResource<StreamStatus>('/live/' + id + '/stream', 2000);
  const session = resource.data,
    reviewer = ['admin', 'supervisor'].includes(user.role),
    owner = session?.owner_id === user.id;
  const [confirm, setConfirm] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  async function stop() {
    setBusy(true);
    try {
      await post('/live/' + id + '/stop', { reason: 'Stopped by authorized operator' });
      setConfirm(false);
      resource.reload();
      stream.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!session)
    return resource.error ? (
      <Unavailable
        title="Camera session unavailable"
        message={resource.error}
        back="/live"
        backLabel="All camera sessions"
        retry={resource.reload}
      />
    ) : (
      <Skeleton />
    );
  const analysis = stream.data?.analysis;
  return (
    <>
      <Link className="back-link" to="/live">
        <ArrowLeft size={15} />
        All camera sessions
      </Link>
      <PageTitle
        tabTitle="Live camera session"
        title={session.title}
        description={`${session.test_recording ? 'Staged test · ' : ''}${dateTime(session.created_at)} · ${session.status}`}
      >
        {session.status === 'active' && (
          <button className="button secondary" onClick={() => setConfirm(true)}>
            <Square size={15} />
            End session
          </button>
        )}
      </PageTitle>
      {error && <ErrorPanel message={error} />}{' '}
      {stream.error && <ErrorPanel message={stream.error} retry={stream.reload} />}{' '}
      {stream.data && !stream.data.available && (
        <ErrorPanel message={stream.data.error || 'Streaming is unavailable.'} retry={stream.reload} />
      )}
      {session.status !== 'active' && (
        <Notice>
          Session {session.status}. {session.stop_reason} The rolling replay has expired.
        </Notice>
      )}
      {reviewer && session.status !== 'active' && session.preserved_cases && (
        <Panel title="Saved investigation cases">
          {session.preserved_cases.length ? (
            <ul>
              {session.preserved_cases.map((c) => (
                <li key={c.id}>
                  <Link to={'/cases/' + c.id}>
                    {c.id} · {c.title}
                  </Link>{' '}
                  · {c.processing_status}
                </li>
              ))}
            </ul>
          ) : (
            <p>No finding from this session was preserved as a case.</p>
          )}
        </Panel>
      )}
      <div className="live-workspace">
        <div className="live-primary">
          {owner && (
            <CameraPublisher
              id={id}
              active={session.status === 'active'}
              available={!!stream.data?.available}
              sideways={!!analysis?.picture_turn}
            />
          )}{' '}
          {reviewer ? (
            <Viewer
              id={id}
              active={session.status === 'active'}
              published={!!stream.data?.published}
              epoch={stream.data?.analysis.epoch}
              turn={stream.data?.analysis.picture_turn}
            />
          ) : (
            <Notice>
              The remote clear feed and findings are restricted to supervisors and administrators. Your camera preview
              remains visible on this phone.
            </Notice>
          )}
        </div>
        <aside className="live-secondary">
          <Panel title="Analysis coverage">
            <dl className="live-metrics">
              <div>
                <dt>Source stream</dt>
                <dd>{analysis?.status || 'Waiting'}</dd>
              </div>
              <div>
                <dt>Violence model</dt>
                <dd>{analysis?.vision || 'Waiting'}</dd>
              </div>
              <div>
                <dt>Visual exchanges</dt>
                <dd>{analysis?.exchange || 'Waiting'}</dd>
              </div>
              <div>
                <dt>Completed windows</dt>
                <dd>
                  {analysis?.video_windows || 0} video · {analysis?.exchange_frames || 0} exchange frames
                </dd>
              </div>
              <div>
                <dt>Skipped windows</dt>
                <dd>
                  {analysis?.skipped_video_windows || 0} video · {analysis?.skipped_exchange_frames || 0} exchange
                  frames
                </dd>
              </div>
              {analysis?.exchange_method === 'learned windows' && (
                <ExchangeCoverage
                  analysis={analysis}
                  reviewId={reviewer && session.status === 'active' ? id : undefined}
                />
              )}
              <div>
                <dt>Recent video result delay (p95)</dt>
                <dd>
                  {analysis?.vision_latency_p95_seconds === undefined
                    ? 'Not measured yet'
                    : `${analysis.vision_latency_p95_seconds}s after window closes`}
                </dd>
              </div>
            </dl>
            <p className="field-help">{analysis?.detail}</p>
            {analysis?.vision_error && <Notice>{analysis.vision_error}</Notice>}
            {analysis?.exchange_error && <Notice>{analysis.exchange_error}</Notice>}
            <p className="field-help">
              A fight alert covers five seconds; the exact moment is unknown. Boxes in saved alert images show where
              people were, not who did what. Visual exchange {analysis?.exchange_method || 'analysis'} targets{' '}
              {analysis?.exchange_sample_hz ?? 'unavailable'} samples per second. Currency is not identified. Other
              queued uploads wait while live analysis is active; in-flight work may still finish.
            </p>
            <p className="field-help">
              No speech, keyword or conversation analysis. Missing or skipped analysis is not evidence of safety.
            </p>
          </Panel>
        </aside>
      </div>
      <Confirm
        open={confirm}
        title="End camera session?"
        label="End session"
        busy={busy}
        onClose={() => setConfirm(false)}
        onConfirm={() => void stop()}
      >
        The camera connection will close. Unpreserved replay expires within 60 seconds. Preserved cases remain in the
        investigation queue.
      </Confirm>
    </>
  );
}

function ExchangeCoverage({ analysis, reviewId }: { analysis: StreamStatus['analysis']; reviewId?: string }) {
  const { exchange_coverage: coverage, last_video_seconds: seen = 0, expired_exchange_frames: expired = 0 } = analysis;
  const recent = seen > 0 ? coverageTimeline(seen, coverage?.recent_scored_intervals ?? []) : null;
  const stamp = (s: number) => timecode(s) + '.' + (Math.floor(s * 10) % 10);
  return (
    <>
      <div>
        <dt>Exchange windows scored</dt>
        <dd>{coverage?.completed_windows ?? 0}</dd>
      </div>
      {coverage?.scored_source_seconds != null && (
        <div>
          <dt>Footage covered by scored windows</dt>
          <dd>{coverage.scored_source_seconds.toFixed(1)} s</dd>
        </div>
      )}
      {recent && (
        <div className="recent-exchange-coverage">
          <dt>Recent footage with an exchange score</dt>
          <dd>
            <strong>
              {recent.scoredSeconds.toFixed(1)} of {(recent.end - recent.start).toFixed(1)} seconds
            </strong>
            <div className="exchange-coverage-track" aria-hidden="true">
              {recent.segments.map((s) => (
                <span
                  key={s.start}
                  className={s.scored ? 'scored' : 'unscored'}
                  style={{ flexGrow: s.end - s.start }}
                />
              ))}
            </div>
            <details>
              <summary>Source intervals</summary>
              <ul>
                {recent.segments.map((s) => (
                  <li key={s.start}>
                    <span>
                      {stamp(s.start)}–{stamp(s.end)}
                    </span>{' '}
                    {s.scored ? 'Scored' : 'No score yet'}
                  </li>
                ))}
              </ul>
            </details>
            {reviewId && analysis.epoch && (
              <IntervalReview key={analysis.epoch} id={reviewId} epoch={analysis.epoch} segments={recent.segments} />
            )}
          </dd>
        </div>
      )}
      <div>
        <dt>Sampling gaps</dt>
        <dd>
          {coverage?.gap_resets ?? 0} history resets
          {analysis.exchange_unsampled_slots != null && (
            <>, {analysis.exchange_unsampled_slots} missed source samples</>
          )}
        </dd>
      </div>
      {expired > 0 && (
        <div>
          <dt>Samples skipped after waiting {analysis.exchange_max_queue_seconds} s</dt>
          <dd>{expired}</dd>
        </div>
      )}
      <div>
        <dt>Recent exchange result delay (p95)</dt>
        <dd>
          {analysis.exchange_latency_p95_seconds == null
            ? 'Not measured yet'
            : analysis.exchange_latency_p95_seconds + 's after source sample'}
        </dd>
      </div>
    </>
  );
}

function CameraPublisher({
  id,
  active,
  available,
  sideways,
}: {
  id: string;
  active: boolean;
  available: boolean;
  sideways: boolean;
}) {
  const video = useRef<HTMLVideoElement>(null),
    connection = useRef<LiveConnection | null>(null);
  const [state, setState] = useState('Camera off'),
    [busy, setBusy] = useState(false),
    [running, setRunning] = useState(false);
  const close = async () => {
    await connection.current?.close();
    setRunning(false);
  };
  useEffect(() => {
    const hidden = () => {
      if (document.hidden) {
        void connection.current?.close();
        setRunning(false);
        setState('Camera stopped because the phone page was hidden. Reconnect to resume.');
      }
    };
    document.addEventListener('visibilitychange', hidden);
    return () => {
      document.removeEventListener('visibilitychange', hidden);
      void connection.current?.close();
    };
  }, []);
  useEffect(() => {
    if (!active) {
      void close();
      setState('Camera off');
    }
  }, [active]);
  async function start() {
    setBusy(true);
    setState('Connecting camera…');
    try {
      await close();
      const peer = new LiveConnection(id, 'publish', (message) => {
        setState(message);
        setRunning(message === 'Connected');
      });
      connection.current = peer;
      await peer.start(video.current!);
    } catch (e) {
      setState((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel
      title="Phone camera"
      action={
        <span className="live-state" role="status">
          {state}
        </span>
      }
    >
      <div className="live-screen">
        <video ref={video} autoPlay muted playsInline aria-label="Phone camera preview" />
        {!running && (
          <div className="live-screen-message">
            <Camera size={30} />
            <p>
              Start this phone’s camera.
              <br />
              Open this session on the reviewer’s computer.
            </p>
          </div>
        )}
      </div>
      <div className="live-controls">
        {running ? (
          <button
            className="button secondary"
            onClick={() => {
              void close();
              setState('Camera off');
            }}
          >
            <Square size={16} />
            Stop camera
          </button>
        ) : (
          <button className="button" disabled={busy || !active || !available} onClick={() => void start()}>
            <Camera size={17} />
            {busy ? 'Connecting…' : 'Start camera'}
          </button>
        )}
        <span>640 × 360 target · 15 fps · video only · no microphone requested</span>
      </div>
      {running && sideways && (
        <p className="field-help" role="status">
          The phone is sending the picture on its side. It is turned upright for analysis and for the reviewer. Turning
          on auto-rotate avoids this.
        </p>
      )}
    </Panel>
  );
}

function Viewer({
  id,
  active,
  published,
  epoch,
  turn = 0,
}: {
  id: string;
  active: boolean;
  published: boolean;
  epoch?: string;
  turn?: number;
}) {
  const video = useRef<HTMLVideoElement>(null),
    connection = useRef<LiveConnection | null>(null),
    latest = useRef<number | undefined>(undefined),
    items = useRef<Finding[]>([]);
  const [state, setState] = useState('Not connected'),
    [error, setError] = useState(''),
    [buffer, setBuffer] = useState(2500),
    [supported, setSupported] = useState<boolean | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]),
    [overlays, setOverlays] = useState<Finding[]>([]),
    [boxes, setBoxes] = useState<ReturnType<typeof boxesAt>>([]),
    [rtp, setRtp] = useState<number | undefined>();
  const [area, setArea] = useState({ left: 0, top: 0, width: 0, height: 0 });
  const [stats, setStats] = useState<{ frames: number; dropped: number; jitter?: number }>({ frames: 0, dropped: 0 }),
    [replay, setReplay] = useState<{ url: string; label: string; audio: boolean } | null>(null),
    [working, setWorking] = useState('');
  const [preserving, setPreserving] = useState<Finding | null>(null);
  const autoStarted = useRef(false),
    currentEpoch = useRef(epoch),
    currentTurn = useRef(turn),
    overlayKey = useRef(''),
    boxKey = useRef('');
  currentEpoch.current = epoch;
  currentTurn.current = turn;
  async function connect() {
    setError('');
    setState('Connecting…');
    try {
      await connection.current?.close();
      const peer = new LiveConnection(id, 'view', setState);
      peer.buffer = buffer;
      connection.current = peer;
      await peer.start(video.current!);
      setSupported(peer.setBuffer(buffer));
    } catch (e) {
      setError((e as Error).message);
      setState('Not connected');
    }
  }
  const connectNow = useRef(connect);
  connectNow.current = connect;
  useEffect(() => {
    if (published && active && !autoStarted.current) {
      autoStarted.current = true;
      void connectNow.current();
    }
  }, [published, active]);
  useEffect(() => {
    if (!active) {
      void connection.current?.close();
      setState('Session ended');
    }
  }, [active]);
  useEffect(
    () => () => {
      void connection.current?.close();
    },
    [],
  );
  useEffect(() => {
    let cancelled = false,
      cursor = 0,
      timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const result = await api<{ items: Finding[] }>(`/live/${id}/results?after=${cursor}`);
        if (cancelled) return;
        if (result.items.length) {
          cursor = result.items.at(-1)!.seq;
          items.current = [
            ...items.current,
            ...result.items.map((f) => ({ ...f, arrivalTiming: timing(f, latest.current) })),
          ].slice(-200);
          setFindings([...items.current]);
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
      if (!cancelled) timer = setTimeout(poll, 500);
    }
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [id]);
  useEffect(() => {
    const v = video.current;
    if (!v) return;
    let handle = 0,
      cancelled = false,
      last = 0;
    const frame = (now: number, meta: VideoFrameCallbackMetadata) => {
      if (cancelled) return;
      const stamp = (meta as VideoFrameCallbackMetadata & { rtpTimestamp?: number }).rtpTimestamp;
      latest.current = stamp;
      const matched =
        stamp === undefined
          ? []
          : items.current.filter(
              (r) => r.epoch === currentEpoch.current && r.flagged && timing(r, stamp) === 'aligned',
            );
      const key = matched.map((r) => r.id).join(',');
      if (overlayKey.current !== key) {
        overlayKey.current = key;
        setOverlays(matched);
      }
      const nextBoxes = boxesAt(
          items.current.filter((r) => r.epoch === currentEpoch.current),
          stamp,
        ),
        nextKey = JSON.stringify(nextBoxes);
      if (boxKey.current !== nextKey) {
        boxKey.current = nextKey;
        setBoxes(nextBoxes);
      }
      if (now - last > 500) {
        setRtp(stamp);
        setArea(pictureArea(v, currentTurn.current));
        last = now;
      }
      handle = v.requestVideoFrameCallback(frame);
    };
    if ('requestVideoFrameCallback' in v) handle = v.requestVideoFrameCallback(frame);
    const timer = setInterval(async () => {
      const quality = v.getVideoPlaybackQuality();
      let jitter: number | undefined;
      try {
        const report = await connection.current?.pc.getStats();
        report?.forEach((r) => {
          if (r.type === 'inbound-rtp' && r.kind === 'video' && r.jitterBufferEmittedCount > 0)
            jitter = (1000 * r.jitterBufferDelay) / r.jitterBufferEmittedCount;
        });
      } catch {
        // Statistics are optional diagnostics; the connection may have just closed.
      }
      if (!cancelled) setStats({ frames: quality.totalVideoFrames, dropped: quality.droppedVideoFrames, jitter });
    }, 2000);
    return () => {
      cancelled = true;
      v.cancelVideoFrameCallback?.(handle);
      clearInterval(timer);
    };
  }, []);
  useEffect(
    () => () => {
      if (replay) URL.revokeObjectURL(replay.url);
    },
    [replay],
  );
  async function openReplay(f: Finding) {
    setWorking(f.id);
    setError('');
    try {
      const response = await fetch(`/api/live/${id}/results/${f.id}/replay`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (!response.ok) throw new Error(errorText(await response.json()));
      setReplay({
        url: URL.createObjectURL(await response.blob()),
        label: findingLabel(f),
        audio: response.headers.get('X-Replay-Audio') === 'true',
      });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking('');
    }
  }
  async function preserve() {
    if (!preserving) return;
    setWorking(preserving.id);
    try {
      const saved = await post<{ id: string }>(`/live/${id}/results/${preserving.id}/preserve`);
      items.current = items.current.map((f) => (f.id === preserving.id ? { ...f, case_id: saved.id } : f));
      setFindings([...items.current]);
      setPreserving(null);
    } catch (e) {
      setError((e as Error).message);
      setPreserving(null);
    } finally {
      setWorking('');
    }
  }
  return (
    <>
      <Panel title="Authorized live feed" action={<span className="live-state">{state}</span>}>
        <div className={turn % 2 ? 'live-screen sideways' : 'live-screen'}>
          <video
            ref={video}
            autoPlay
            playsInline
            muted
            aria-label="Authorized clear live feed"
            style={turn % 2 ? { transform: `translate(-50%, -50%) rotate(${turn * -90}deg)` } : undefined}
          />
          {overlays.length > 0 && (
            <div className="stream-indicator">
              Review indicator ·{' '}
              {overlays
                .map((f) =>
                  f.kind === 'violence' ? 'Possible physical conflict' : 'Possible handover · pending review',
                )
                .join(' · ')}
            </div>
          )}
          {boxes.map((b, i) => (
            <div
              key={i}
              className="stream-box"
              style={{
                left: area.left + b.xyxy[0] * area.width,
                top: area.top + b.xyxy[1] * area.height,
                width: (b.xyxy[2] - b.xyxy[0]) * area.width,
                height: (b.xyxy[3] - b.xyxy[1]) * area.height,
              }}
            >
              <span>{b.label}</span>
            </div>
          ))}
        </div>
        <div className="live-controls">
          <button className="button secondary" disabled={!active || !published} onClick={() => void connect()}>
            Reconnect viewer
          </button>
          <button className="text-link" onClick={() => void video.current?.play()}>
            <Play size={15} />
            Play
          </button>
        </div>
        <div className="stream-buffer">
          <label htmlFor="playback-buffer">Requested viewing buffer: {(buffer / 1000).toFixed(1)}s</label>
          <input
            id="playback-buffer"
            type="range"
            min="0"
            max="4000"
            step="500"
            value={buffer}
            onChange={(e) => {
              const value = Number(e.target.value);
              setBuffer(value);
              if (connection.current) setSupported(connection.current.setBuffer(value));
            }}
          />
          <p className="field-help">
            {supported === false
              ? 'This browser cannot control its WebRTC buffer. Playback continues with the browser default.'
              : 'Browser-controlled target, capped at 4 seconds. Playback remains at normal speed and never waits for AI.'}{' '}
            Observed average receiver buffer:{' '}
            {stats.jitter === undefined ? 'measuring' : `${(stats.jitter / 1000).toFixed(2)}s`}.
          </p>
        </div>
        <p className="field-help">
          {stats.frames} presented/decoded frames · {stats.dropped} browser drops ·{' '}
          {rtp === undefined ? 'Frame timestamp unavailable; overlays disabled.' : `Source RTP ${rtp}`} · Clear access
          is audited.
        </p>
      </Panel>
      {error && (
        <>
          <ErrorPanel message={error} />
          <p className="field-help">
            For connection failures, use Reconnect viewer. Replay and preservation can be retried below. Findings
            refresh automatically.
          </p>
          <button className="text-link" onClick={() => setError('')}>
            Dismiss error
          </button>
        </>
      )}
      <Panel title="Timestamped findings" action={<span>{findings.length} recent results</span>}>
        <p className="field-help">
          Late results belong to earlier video. Replay is available for up to 60 seconds, subject to the memory limit.
          Preserve an interval to create a protected investigation case.
        </p>
        {!findings.length ? (
          <Empty title="Waiting for analysis">
            The picture plays independently. Available models will publish results here.
          </Empty>
        ) : (
          <div className="stream-findings">
            {[...findings]
              .reverse()
              .slice(0, 40)
              .map((f) => (
                <article
                  key={f.id}
                  data-finding-id={f.id}
                  className={f.flagged ? 'stream-finding flagged' : 'stream-finding'}
                >
                  <div>
                    <strong>
                      {findingLabel(f)}
                      {f.camera_moving && ' · camera was moving'}
                    </strong>
                    <span className="stream-timing">
                      {f.epoch !== epoch
                        ? 'Previous connection'
                        : f.arrivalTiming === 'late'
                          ? 'Earlier video · late result'
                          : timing(f, rtp) === 'aligned'
                            ? 'Matches current playback'
                            : 'Timestamped result'}
                    </span>
                  </div>
                  <small>
                    {dateTime(f.created_at)} · Source {timecode(f.start_seconds)}–{timecode(f.end_seconds)} · RTP{' '}
                    {f.start_rtp}–{f.end_rtp} · {f.inference_seconds.toFixed(2)}s inference
                  </small>
                  <p>{f.detail}</p>
                  {f.confidence !== undefined && (
                    <p>{evidenceScore(f.confidence, f.kind, undefined, f.confidence_type)}</p>
                  )}
                  {f.snapshot_jpeg && (
                    <figure className={f.kind === 'violence' ? 'exchange-snapshot fight' : 'exchange-snapshot'}>
                      <div
                        style={{
                          position: 'relative',
                          aspectRatio: `${f.snapshot_width || 640}/${f.snapshot_height || 360}`,
                        }}
                      >
                        <img
                          src={'data:image/jpeg;base64,' + f.snapshot_jpeg}
                          alt={
                            f.kind === 'violence'
                              ? 'Source frame from a possible physical conflict'
                              : 'Source frame for an uncertain visual exchange'
                          }
                          style={{ width: '100%', height: '100%', display: 'block' }}
                        />
                        {boxesAt([f], f.snapshot_rtp).map((b, i) => (
                          <div
                            key={i}
                            className="stream-box"
                            style={{
                              left: `${b.xyxy[0] * 100}%`,
                              top: `${b.xyxy[1] * 100}%`,
                              width: `${(b.xyxy[2] - b.xyxy[0]) * 100}%`,
                              height: `${(b.xyxy[3] - b.xyxy[1]) * 100}%`,
                            }}
                          >
                            <span>{b.label}</span>
                          </div>
                        ))}
                      </div>
                      <figcaption>
                        {f.kind === 'violence'
                          ? 'One frame from the middle of these five seconds. The exact moment and who did what remain unknown.'
                          : `Exact source snapshot · ${timecode(f.end_seconds)}. Object type and intent remain unknown.`}
                      </figcaption>
                    </figure>
                  )}
                  <div className="live-controls">
                    {active && (!epoch || f.epoch === epoch) ? (
                      <button className="button secondary" disabled={!!working} onClick={() => void openReplay(f)}>
                        Replay interval
                      </button>
                    ) : (
                      <span className="field-help">Rolling replay expired</span>
                    )}
                    {f.case_id ? (
                      <Link to={'/cases/' + f.case_id}>Open preserved case</Link>
                    ) : (
                      active &&
                      (!epoch || f.epoch === epoch) && (
                        <button className="text-link" disabled={!!working} onClick={() => setPreserving(f)}>
                          Preserve for review
                        </button>
                      )
                    )}
                  </div>
                </article>
              ))}
          </div>
        )}
      </Panel>
      {replay && (
        <Panel
          title={'Replay · ' + replay.label}
          action={
            <button className="text-link" onClick={() => setReplay(null)}>
              Close replay
            </button>
          }
        >
          <video
            className="stream-replay"
            src={replay.url}
            controls
            playsInline
            aria-label="Original interval replay"
          />
          <p className="field-help">
            Begins at the preceding keyframe. Silent visual evidence. The live feed continues above.
          </p>
        </Panel>
      )}
      <Confirm
        open={!!preserving}
        title="Preserve this interval?"
        label="Create investigation case"
        busy={!!working}
        onClose={() => setPreserving(null)}
        onConfirm={() => void preserve()}
      >
        Store this original interval as encrypted evidence for the existing privacy and human-review pipeline.
        Processing starts when live analysis releases the laptop.
      </Confirm>
    </>
  );
}
