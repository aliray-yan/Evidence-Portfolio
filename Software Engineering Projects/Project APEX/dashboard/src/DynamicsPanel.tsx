import { useState } from 'react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { channels, type Dynamics, type Sample, type Wheel } from './contract';

const corners = ['fl', 'fr', 'rl', 'rr'] as const;
const names = { fl: 'Front left', fr: 'Front right', rl: 'Rear left', rr: 'Rear right' };
const colors = ['#cc6538', '#677fa3', '#448267', '#a27caa'];
const wheelFields = Object.entries(channels).filter(([key, value]) => key.startsWith('dynamics.wheels.fl.') && value.unit !== 'boolean' && value.unit !== 'category');
const bodyFields = Object.entries(channels).filter(([key, value]) => key.startsWith('dynamics.') && !key.includes('.wheels.') && value.unit !== 'boolean');
const fmt = (v: number, digits = 1) => v.toLocaleString(undefined, { maximumFractionDigits: digits });

export function DynamicsPanel({ data, latest }: { data: Sample[]; latest: Dynamics }) {
  const [wheelField, setWheelField] = useState('normal_load_n');
  const [bodyField, setBodyField] = useState('yaw_rate_rad_s');
  const wheelMeta = wheelFields.find(([key]) => key.endsWith(`.${wheelField}`))![1];
  const bodyMeta = bodyFields.find(([key]) => key === `dynamics.${bodyField}`)![1];
  const wheelData = data.map(s => ({ time_s: s.simulation_time_us / 1e6, ...Object.fromEntries(corners.map(c => [c, s.dynamics?.wheels[c][wheelField as keyof Wheel]])) }));
  const bodyData = data.map(s => ({ time_s: s.simulation_time_us / 1e6, value: s.dynamics?.[bodyField as keyof Dynamics] }));
  return <section className="card dynamics-card">
    <div className="card-heading"><div><p className="eyebrow">FOUR-WHEEL MODEL</p><h2>Contact, grip & component state</h2></div><span className="channel-tag">Temperatures, wear and forces are model estimates</span></div>
    <div className="lap-strip">
      <span>Lap <strong>{latest.lap}</strong> · Sector {latest.sector}</span>
      <span>{latest.lap_valid ? 'Current lap valid' : 'Current lap invalid'} · {latest.on_track ? 'On track' : 'Off track'}</span>
      <span>Lap time <strong>{fmt(latest.lap_elapsed_us / 1e6, 2)} s</strong></span>
      <span>Last lap <strong>{latest.last_lap_us ? `${fmt(latest.last_lap_us / 1e6, 2)} s · ${latest.last_lap_valid ? 'valid' : 'invalid'}` : '—'}</strong></span>
    </div>
    <div className="wheel-grid">{corners.map((corner, index) => {
      const wheel = latest.wheels[corner];
      return <article key={corner} className="wheel-card" style={{ borderTopColor: colors[index] }}>
        <h3>{names[corner]}</h3><p>{wheel.contact ? 'Grounded' : 'Airborne'} · {wheel.surface}</p>
        <dl><div><dt>Load</dt><dd>{fmt(wheel.normal_load_n, 0)} N</dd></div><div><dt>Compression</dt><dd>{fmt(wheel.compression_m * 1000, 0)} mm</dd></div><div><dt>Tyre / brake</dt><dd>{fmt(wheel.tyre_temp_c, 0)} / {fmt(wheel.brake_temp_c, 0)} °C</dd></div><div><dt>Wear</dt><dd>{fmt(wheel.wear * 100, 3)}%</dd></div></dl>
      </article>;
    })}</div>
    <div className="dynamics-plots">
      <div><label className="channel-picker">Wheel signal <select value={wheelField} onChange={e => setWheelField(e.target.value)}>{wheelFields.map(([key, field]) => <option key={key} value={key.split('.').at(-1)}>{field.label} · {field.unit}</option>)}</select></label><Trace data={wheelData} series={corners.map((key, i) => ({ key, name: names[key], color: colors[i] }))} unit={wheelMeta.unit} /><p className="chart-caption">{wheelMeta.provenance.replaceAll('_', ' ')} · four independent wheels</p></div>
      <div><label className="channel-picker">Vehicle signal <select value={bodyField} onChange={e => setBodyField(e.target.value)}>{bodyFields.map(([key, field]) => <option key={key} value={key.split('.').at(-1)}>{field.label} · {field.unit}</option>)}</select></label><Trace data={bodyData} series={[{ key: 'value', name: bodyMeta.label, color: '#677fa3' }]} unit={bodyMeta.unit} /><p className="chart-caption">{bodyMeta.provenance.replaceAll('_', ' ')} · synchronized simulation time</p></div>
    </div>
    <div className="diagnostics-strip"><span>Contacts <strong>{latest.contact_count}/4</strong></span><span>Physics <strong>{fmt(latest.physics_step_ms, 2)} ms</strong></span><span>Frame <strong>{fmt(latest.frame_ms, 1)} ms</strong></span><span>Slow frames <strong>{latest.slow_frames}</strong></span><span>Physics overruns <strong>{latest.physics_overruns}</strong></span><span>Solver limits <strong>{latest.solver_warnings}</strong></span><span>Off-track entries <strong>{latest.offtrack_events}</strong></span><span>Large yaw/slip entries <strong>{latest.spin_events}</strong></span>{latest.collision_events !== undefined && <><span>Barrier impacts <strong>{latest.collision_events}</strong></span><span>Returns to track <strong>{latest.recoveries}</strong></span><span>Driving aids <strong>{latest.aids_enabled ? (latest.abs_active ? 'ABS active' : latest.tc_active ? 'traction active' : 'on') : 'off'}</strong></span></>}</div>
  </section>;
}

function Trace({ data, series, unit }: { data: object[]; series: { key: string; name: string; color: string }[]; unit: string }) {
  return <ResponsiveContainer width="100%" height={240}><LineChart data={data} syncId="simulation-time" margin={{ top: 15, right: 12, left: 0, bottom: 0 }}>
    <CartesianGrid stroke="#dfe4df" strokeDasharray="3 5" vertical={false} />
    <XAxis dataKey="time_s" type="number" domain={['dataMin', 'dataMax']} tickFormatter={v => `${Number(v).toFixed(1)}s`} minTickGap={45} tick={{ fontSize: 10 }} />
    <YAxis tick={{ fontSize: 10 }} width={48} tickFormatter={v => fmt(Number(v), 2)} />
    <Tooltip labelFormatter={v => `Simulation ${Number(v).toFixed(3)} s`} formatter={(v, name) => [`${fmt(Number(v), 3)} ${unit}`, name]} />
    {series.map(s => <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} dot={false} isAnimationActive={false} strokeWidth={1.7} />)}
    <Legend iconType="plainline" wrapperStyle={{ fontSize: 10 }} />
  </LineChart></ResponsiveContainer>;
}
