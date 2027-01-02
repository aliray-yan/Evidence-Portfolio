import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera } from 'lucide-react';
import { api } from '../api';
import { Panel, useResource } from '../components';
import { timecode } from '../types';
import {
  LiveConnection,
  coverageTimeline,
  findingLabel,
  type Finding,
  type LiveSession,
  type StreamStatus,
} from '../live';

/** Every active camera on one screen. Opening one shows its replay, findings and controls. */
export default function CameraWall({ sessions }: { sessions: LiveSession[] }) {
  return (
    <Panel
      title="Live now"
      action={<span className="live-state">{sessions.length === 1 ? '1 camera' : sessions.length + ' cameras'}</span>}
    >
      <ul className="camera-wall">
        {sessions.map((s) => (
          <CameraTile key={s.id} session={s} />
        ))}
      </ul>
    </Panel>
  );
}

function CameraTile({ session }: { session: LiveSession }) {
  const video = useRef<HTMLVideoElement>(null),
    connection = useRef<LiveConnection | null>(null);
  const [state, setState] = useState(''),
    [connected, setConnected] = useState(false),
    [alerts, setAlerts] = useState<Finding[]>([]),
    [alertsError, setAlertsError] = useState('');
  const { data: stream, error: streamError } = useResource<StreamStatus>('/live/' + session.id + '/stream', 3000);
  const published = !!stream?.published,
    analysis = stream?.analysis,
    turn = analysis?.picture_turn ?? 0;

  async function connect() {
    await connection.current?.close();
    const peer = new LiveConnection(session.id, 'view', (message) => {
      if (connection.current !== peer) return;
      setState(message);
      setConnected(message === 'Connected');
    });
    connection.current = peer;
    setState('Connecting…');
    try {
      await peer.start(video.current!);
    } catch (e) {
      if (connection.current !== peer) return;
      setConnected(false);
      setState((e as Error).message);
    }
  }
  const connectNow = useRef(connect);
  connectNow.current = connect;
  useEffect(() => {
    if (!published) return;
    void connectNow.current();
    return () => {
      const peer = connection.current;
      connection.current = null;
      setConnected(false);
      setState('');
      void peer?.close();
    };
  }, [published]);

  useEffect(() => {
    let cancelled = false,
      cursor = 0,
      timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const { items } = await api<{ items: Finding[] }>(`/live/${session.id}/results?after=${cursor}`);
        if (cancelled) return;
        setAlertsError('');
        if (items.length) {
          cursor = items.at(-1)!.seq;
          const flagged = items.filter((f) => f.flagged);
          if (flagged.length) setAlerts((shown) => [...shown, ...flagged]);
        }
      } catch (e) {
        if (!cancelled) setAlertsError((e as Error).message);
      }
      if (!cancelled) timer = setTimeout(poll, 2000);
    }
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [session.id]);

  const latest = alerts.at(-1),
    seen = analysis?.last_video_seconds ?? 0,
    checked =
      analysis?.exchange_method === 'learned windows' && seen > 0
        ? coverageTimeline(seen, analysis.exchange_coverage?.recent_scored_intervals ?? [])
        : null;
  return (
    <li className="camera-tile">
      <div className={turn % 2 ? 'live-screen sideways' : 'live-screen'}>
        <video
          ref={video}
          autoPlay
          playsInline
          muted
          aria-label={'Live picture from ' + session.title}
          style={turn % 2 ? { transform: `translate(-50%, -50%) rotate(${turn * -90}deg)` } : undefined}
        />
        {!connected && (
          <div className="live-screen-message">
            <Camera size={26} />
            <p role="status">
              {published ? state || 'Connecting…' : streamError || stream?.error || 'Waiting for this phone’s camera.'}
            </p>
            {published && state !== 'Connecting…' && (
              <button className="button secondary" onClick={() => void connect()}>
                Reconnect
              </button>
            )}
          </div>
        )}
      </div>
      <div className="camera-tile-text">
        <h3>
          <Link to={'/live/' + session.id}>{session.title}</Link>
        </h3>
        {latest ? (
          <p className="camera-alert" role="status">
            <strong>{findingLabel(latest)}</strong>
            <span>
              At {timecode(latest.start_seconds)}
              {latest.camera_moving && ' · camera was moving'}
              {alerts.length > 1 ? ` · ${alerts.length} alerts in this session` : ''}
            </span>
          </p>
        ) : (
          <p>No alerts so far. This does not mean nothing happened.</p>
        )}
        {alertsError && <p className="camera-alert">Alerts could not be loaded. {alertsError}</p>}
        {checked && (
          <p>
            Checked for handovers: {checked.scoredSeconds.toFixed(0)} of the last{' '}
            {(checked.end - checked.start).toFixed(0)} seconds
          </p>
        )}
      </div>
    </li>
  );
}
