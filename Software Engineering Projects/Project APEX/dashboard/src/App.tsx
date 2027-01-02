import { useEffect, useRef, useState } from 'react';
import { Brush, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { get, type Config, type Health, type Session } from './api';
import { channels, type Sample } from './contract';
import { DynamicsPanel } from './DynamicsPanel';

type Point = Sample & { time_s: number; speed_kmh: number; throttle_pct: number; brake_pct: number };
const number = (value: number | undefined, digits = 0) => value === undefined ? '—' : value.toLocaleString(undefined, { maximumFractionDigits: digits });
const short = (id: string) => id.slice(0, 8).toUpperCase();
const clock = (date: string) => new Date(date).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

function SignalChart({ data, mode }: { data: Point[]; mode: 'speed' | 'inputs' }) {
  return <ResponsiveContainer width="100%" height={mode === 'speed' ? 270 : 180}>
    <LineChart data={data} syncId="simulation-time" margin={{ top: 12, right: 15, left: -18, bottom: 0 }}>
      <CartesianGrid stroke="#dfe4df" strokeDasharray="3 5" vertical={false} />
      <XAxis dataKey="time_s" type="number" domain={['dataMin', 'dataMax']} tickFormatter={v => `${Number(v).toFixed(1)}s`} tick={{ fill: '#75817d', fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={45} />
      <YAxis domain={mode === 'inputs' ? [-100, 100] : [0, 'auto']} tick={{ fill: '#75817d', fontSize: 11 }} axisLine={false} tickLine={false} />
      {mode === 'speed' && <YAxis yAxisId="rpm" orientation="right" domain={[0, 15000]} tick={{ fill: '#75817d', fontSize: 10 }} axisLine={false} tickLine={false} width={40} />}
      {mode === 'inputs' && <YAxis yAxisId="steering" orientation="right" domain={[-1, 1]} tick={{ fill: '#75817d', fontSize: 10 }} axisLine={false} tickLine={false} width={30} />}
      <Tooltip labelFormatter={v => `Simulation ${Number(v).toFixed(3)} s`} contentStyle={{ background: '#fffef8', border: '1px solid #d3dbd2', borderRadius: 8 }} formatter={(v, name) => [Number(v).toFixed(1), name]} />
      {mode === 'speed' ? <>
        <Line dataKey="speed_kmh" name="Speed · km/h" stroke="#cc6538" strokeWidth={2.5} dot={false} isAnimationActive={false} />
        <Line yAxisId="rpm" dataKey="rpm" name="RPM · model-estimated" stroke="#677fa3" strokeWidth={1.5} dot={false} isAnimationActive={false} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 11 }} />
      </> : <>
        <Line dataKey="throttle_pct" name="Throttle · %" stroke="#448267" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line dataKey="brake_pct" name="Brake · %" stroke="#cc6538" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line yAxisId="steering" dataKey="steering" name="Steering · normalized" stroke="#677fa3" strokeWidth={1.5} dot={false} isAnimationActive={false} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 11 }} />
      </>}
      {mode === 'speed' && <Brush dataKey="time_s" height={22} stroke="#bdc9bc" fill="#f3f5ee" tickFormatter={v => `${Number(v).toFixed(1)}s`} />}
    </LineChart>
  </ResponsiveContainer>;
}

export default function App() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [config, setConfig] = useState<Config | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [data, setData] = useState<Point[]>([]);
  const [selected, setSelected] = useState('');
  const selection = useRef('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [showConnection, setShowConnection] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const expectedSelection = selection.current;
      try {
        const [nextSessions, nextConfig, nextHealth] = await Promise.all([
          get<Session[]>('/api/v1/sessions?limit=30', controller.signal),
          get<Config>('/api/v1/config', controller.signal),
          get<Health>('/health', controller.signal),
        ]);
        const id = nextSessions.some(s => s.session_id === selection.current) ? selection.current : nextSessions[0]?.session_id ?? '';
        const samples = id ? await get<Sample[]>(`/api/v1/sessions/${id}/telemetry?limit=600`, controller.signal) : [];
        if (controller.signal.aborted || selection.current !== expectedSelection) return;
        setSessions(nextSessions); setConfig(nextConfig); setHealth(nextHealth);
        if (selection.current !== id) { selection.current = id; setSelected(id); }
        setData(samples.map(s => ({ ...s, time_s: s.simulation_time_us / 1e6, speed_kmh: s.speed_mps * 3.6, throttle_pct: s.throttle * 100, brake_pct: s.brake * 100 })));
        setError('');
      } catch (caught) {
        if (controller.signal.aborted) return;
        setError(caught instanceof Error ? caught.message : 'The local service is unavailable.');
      } finally {
        if (!controller.signal.aborted) { setLoading(false); timer = setTimeout(poll, 500); }
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, []);

  const session = sessions.find(s => s.session_id === selected);
  const latest = session?.latest ?? undefined;
  const stale = !session?.last_received_at || Date.now() - Date.parse(session.last_received_at) > 3000;
  const live = session?.state === 'running' && !stale && !error;
  const state = error ? 'SERVICE OFFLINE' : live ? 'LIVE SIGNAL' : session?.state === 'completed' ? 'RECORDED SESSION' : latest ? 'SIGNAL PAUSED' : 'WAITING FOR SIMULATOR';
  const connectionHelp = <div className="connection-guide">
    <p className="eyebrow">YOUR FIRST CONNECTION</p>
    <h2>Drive. Stream. Understand.</h2>
    <p>Run Apex Racing Simulator on your phone to create a session. Your vehicle model supplies every signal here.</p>
    <ol>
      <li><span>01</span><div><strong>Start the local service</strong><p>Enable LAN mode and use your computer’s Wi-Fi address.</p></div></li>
      <li><span>02</span><div><strong>Connect your simulator</strong><p>Enter the server address and its pairing token, then test the connection.</p></div></li>
      <li><span>03</span><div><strong>Start a session and drive</strong><p>The charts appear as your first samples are committed.</p></div></li>
    </ol>
    <div className="connection-note">{config?.lan_enabled ? 'LAN mode enabled · pairing protects ingestion' : 'Localhost mode · enable LAN to connect a phone'}<br />Same Wi-Fi network · no cloud account required</div>
  </div>;

  return <div className="app-shell">
    <aside className="rail">
      <a className="brand" href="/" aria-label="ApexTelemetry home"><span className="brand-mark">A<span>/</span></span><span>APEX<span className="brand-small">TELEMETRY</span></span></a>
      <div className="workspace-label">RACE WORKSPACE</div>
      <div className="nav-current"><span>◈</span> Telemetry overview</div>
      <button className="nav-button" onClick={() => setShowConnection(!showConnection)}><span>↗</span> Connection setup</button>
      <div className="session-heading">SESSIONS <span>{sessions.length}</span></div>
      <div className="session-list">{sessions.length ? sessions.map(item => <button key={item.session_id} className={`session-link ${selected === item.session_id ? 'selected' : ''}`} onClick={() => { selection.current = item.session_id; setSelected(item.session_id); setData([]); }}>
        <span className={`session-dot ${item.state === 'completed' ? 'saved' : ''}`} /><span><strong>{short(item.session_id)}</strong><small>{clock(item.created_at)} · {item.count.toLocaleString()} samples</small></span><span className="session-arrow">›</span>
      </button>) : <p className="no-sessions">Your driving sessions<br />will appear here.</p>}</div>
      <div className="rail-footer"><span className="small-dot" /> LOCAL FIRST<p>Independent simulator telemetry<br />Build 0.2 · Vehicle dynamics</p></div>
    </aside>
    <main>
      <header className="topbar"><div><span>Workspace</span><span className="slash">/</span> Telemetry overview</div><span className="local-badge"><span className="small-dot" /> LOCAL WORKSTATION</span></header>
      <div className="page-content">
        <div className="page-title"><div><p className="eyebrow">APEX RACE ENGINEERING</p><h1>Telemetry overview<span>.</span></h1><p>Follow the drive, one signal at a time.</p></div><button className="outline-button" onClick={() => setShowConnection(!showConnection)}>↗ Connect simulator</button></div>
        {error && <div className="error-banner" role="alert">{error} Retrying automatically. Values below are last received.</div>}
        <div className="status-strip"><span className={`signal-badge ${live ? 'live' : ''}`}><span className="small-dot" />{loading ? 'CONNECTING TO SERVICE' : state}</span><span>{session ? `SESSION ${short(session.session_id)}` : 'No session selected'}</span><span className="status-right">{health ? 'Storage connected' : 'Checking storage'} <span>·</span> Schema {session?.schema_version ?? config?.schema_version ?? '—'}</span></div>
        {sessions.length > 0 && <label className="mobile-session-picker">Session <select value={selected} onChange={event => { selection.current = event.target.value; setSelected(event.target.value); setData([]); }}>{sessions.map(item => <option key={item.session_id} value={item.session_id}>{short(item.session_id)} · {clock(item.created_at)} · {item.state}</option>)}</select></label>}
        {showConnection && <section className="card setup-card">{connectionHelp}<button className="outline-button" onClick={() => setShowConnection(false)}>Close setup</button></section>}
        <div className="metrics-grid">
          <Metric label="VEHICLE SPEED" value={number(latest ? latest.speed_mps * 3.6 : undefined, 1)} unit="km/h" note="Physics-derived" accent />
          <Metric label="ENGINE SPEED" value={number(latest?.rpm)} unit="RPM" note="Model-estimated" />
          <Metric label="GEAR" value={latest ? (latest.gear < 0 ? 'R' : `0${latest.gear}`) : '—'} unit="AUTO" note="Model-estimated" />
          <Metric label="SIMULATION TIME" value={number(latest ? latest.simulation_time_us / 1e6 : undefined, 2)} unit="s" note="Fixed timestep · 60 Hz" />
        </div>
        {data.length ? <div className="analysis-grid">
          <section className="card chart-card"><div className="card-heading"><div><p className="eyebrow">VEHICLE DYNAMICS</p><h2>Speed & engine trace</h2></div><span className="channel-tag">km/h left · RPM right</span></div><SignalChart data={data} mode="speed" /><div className="chart-caption">Latest {data.length} persisted samples · drag the range handles to inspect · hover for simulation time</div><div className="card-heading inputs-heading"><h2>Driver inputs</h2><span className="channel-tag">Inputs % left · steering right</span></div><SignalChart data={data} mode="inputs" /></section>
          <section className="card pipeline-card"><p className="eyebrow">STREAM INTEGRITY</p><h2>Pipeline health</h2><Pipeline session={session} health={health} /><div className="model-note"><span>i</span><p>{session?.physics_model_version}<br />{latest?.dynamics ? 'Four-wheel contact, suspension and tyre approximation. Educational model with estimated component states.' : 'Legacy bicycle model recording. Wheel and component channels were not recorded.'}</p></div></section>
        </div> : <section className="card waiting-card"><div className="waiting-visual" aria-hidden="true"><div className="track-ring" /><span className="track-car" /><div className="track-center">A<span>/</span></div><span className="visual-caption">READY WHEN YOU ARE</span></div>{connectionHelp}</section>}
        {data.length > 0 && latest?.dynamics && <DynamicsPanel data={data} latest={latest.dynamics} />}
        <footer className="page-footer"><span><span className="small-dot" /> {sessions.length ? 'Committed local session data' : 'No race data yet'} · AI disabled</span><span>SI values stored · display conversions documented</span></footer>
        <details className="channel-details"><summary>Channel units & provenance</summary><div>{Object.entries(channels).map(([key, channel]) => <p key={key}><strong>{channel.label}</strong><span>{channel.unit} · {channel.provenance.replaceAll('_', ' ')}</span></p>)}</div></details>
      </div>
    </main>
  </div>;
}

function Metric({ label, value, unit, note, accent = false }: { label: string; value: string; unit: string; note: string; accent?: boolean }) {
  return <section className={`card metric ${accent ? 'metric-accent' : ''}`}><p className="eyebrow">{label}</p><div className="metric-value">{value}<span>{unit}</span></div><p className="metric-note"><span />{note}</p></section>;
}
function Pipeline({ session, health }: { session: Session | undefined; health: Health | null }) {
  const rows: [string, number | undefined][] = [['Committed samples', session?.count], ['Missing sequences', session?.missing_samples], ['Duplicate samples', session?.duplicate_samples], ['Rejected batches', session?.rejected_batches], ['Client queue', session?.latest?.client_queue_depth], ['Client drops', session?.latest?.client_dropped_samples], ['Storage failures', health?.storage_failures]];
  return <dl>{rows.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{number(value)}</dd></div>)}</dl>;
}
