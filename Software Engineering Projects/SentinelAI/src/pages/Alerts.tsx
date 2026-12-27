import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowRight, BellRing, Clock3, MapPin, Radio, ShieldCheck } from 'lucide-react';
import {
  Confirm,
  Empty,
  ErrorPanel,
  Notice,
  PageTitle,
  Pagination,
  RiskBadge,
  Skeleton,
  Source,
  Status,
  SyncStatus,
  useResource,
} from '../components';
import { Page, TeamMember, dateTime, evidenceScore, statusLabel } from '../types';
import { post } from '../api';
import { useApp } from '../main';
import ExternalNotification, { type Alert, type Delivery } from './ExternalNotification';

interface LiveAlert {
  id: string;
  title: string;
  session_id: string;
  case_id: string | null;
  start_seconds: number;
  end_seconds: number;
  confidence: number | null;
  confidence_type: string;
}

export default function Alerts() {
  const { notify, user } = useApp();
  const [params, setParams] = useSearchParams();
  const { data, error, loading, reload, updatedAt } = useResource<Page<Alert>>('/alerts?' + params.toString(), 10000);
  const { data: team } = useResource<TeamMember[]>('/team');
  const [selected, setSelected] = useState<Alert | null>(null),
    [action, setAction] = useState('acknowledge'),
    [reason, setReason] = useState(''),
    [assigned, setAssigned] = useState(''),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState(''),
    [confirm, setConfirm] = useState(false);
  const liveAlerts = useResource<{ items: LiveAlert[] }>(
    ['admin', 'supervisor'].includes(user.role) ? '/live-review-alerts' : null,
    10000,
  );
  const { data: delivery } = useResource<Delivery>('/notifications/status');
  const update = (key: string, value: string) => {
    const p = new URLSearchParams(params);
    if (value) p.set(key, value);
    else p.delete(key);
    if (key !== 'page') p.delete('page');
    setParams(p);
  };
  async function save() {
    if (!selected) return;
    setBusy(true);
    setErr('');
    try {
      await post(`/alerts/${selected.id}/action`, {
        action,
        reason,
        version: selected.version,
        ...(action === 'assign' ? { assigned_to: assigned } : {}),
      });
      notify('Alert response recorded. Notification delivery is tracked separately.');
      setSelected(null);
      setConfirm(false);
      setReason('');
      reload();
    } catch (e) {
      setErr((e as Error).message);
      setConfirm(false);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        title="Alert center"
        description="Coordinate a human response to safety concerns and escalated cases."
      />
      <Notice tone="warning">
        <strong>{delivery?.enabled ? 'External provider configured.' : 'Local response log.'}</strong>{' '}
        {delivery?.detail || 'Checking notification availability…'} No emergency call or dispatch is performed
        automatically.
      </Notice>
      {liveAlerts.error && (
        <ErrorPanel message={'Live visual alerts could not load: ' + liveAlerts.error} retry={liveAlerts.reload} />
      )}
      {liveAlerts.data?.items.length ? (
        <section className="panel section-gap">
          <div className="panel-heading">
            <h2>Live visual exchange alerts</h2>
          </div>
          {liveAlerts.data.items.map((a) => (
            <article className="alert-row" key={a.id}>
              <BellRing size={20} />
              <div>
                <h3>{a.title}</h3>
                <p>
                  Pending human review · source {Number(a.start_seconds).toFixed(1)}–{Number(a.end_seconds).toFixed(1)}{' '}
                  seconds · {evidenceScore(a.confidence, 'visual_exchange', undefined, a.confidence_type)}
                </p>
                <p className="field-help">
                  An unidentified object transfer may be routine. Currency and intent are not established.
                </p>
                <Link to={a.case_id ? '/cases/' + a.case_id : '/live/' + a.session_id}>
                  {a.case_id ? 'Open preserved case' : 'Inspect timestamped snapshot and replay'}
                </Link>
              </div>
            </article>
          ))}
        </section>
      ) : null}
      <div className="alerts-layout">
        <section className="panel">
          <div className="panel-heading">
            <div>
              <SyncStatus updatedAt={updatedAt} error={error} />
              <h2>
                Safety & review alerts <span className="count-label">{data?.total ?? '…'}</span>
              </h2>
            </div>
            <select
              aria-label="Filter alert status"
              value={params.get('status') || ''}
              onChange={(e) => update('status', e.target.value)}
            >
              <option value="">All statuses</option>
              {['open', 'acknowledged', 'escalated', 'resolved'].map((s) => (
                <option key={s} value={s}>
                  {statusLabel(s)}
                </option>
              ))}
            </select>
          </div>
          {error ? (
            <ErrorPanel message={error} retry={reload} />
          ) : loading ? (
            <Skeleton />
          ) : data?.items.length ? (
            <>
              {data.items.map((a) => (
                <article key={a.id} className={'alert-row ' + (selected?.id === a.id ? 'selected' : '')}>
                  <div className={'alert-symbol ' + (a.severity === 'Emergency' ? 'urgent' : '')}>
                    <BellRing size={20} />
                  </div>
                  <div className="alert-main">
                    <div className="alert-title">
                      <h3>{a.kind === 'visual_exchange' ? 'Possible Handover – Pending Human Review' : a.title}</h3>
                      <Source synthetic={a.synthetic} testRecording={a.test_recording} />
                    </div>
                    <div className="alert-meta">
                      <span>
                        <MapPin size={13} />
                        {a.location || 'Location unavailable'}
                      </span>
                      <span>
                        <Clock3 size={13} />
                        {dateTime(a.created_at)}
                      </span>
                    </div>
                    <div className="alert-badges">
                      <RiskBadge label={a.severity} />
                      <Status value={a.status} />
                      <span>{a.evidence_count} evidence artifacts</span>
                    </div>
                    <p>
                      {statusLabel(a.kind)} · {a.assigned_name || 'Unassigned'}
                    </p>
                    <div className="alert-links">
                      <button
                        className="text-link"
                        onClick={() => {
                          setSelected(a);
                          setAction(a.status === 'open' ? 'acknowledge' : 'resolve');
                          setReason('');
                          setErr('');
                        }}
                      >
                        View response log
                        <ArrowRight size={14} />
                      </button>
                      <Link to={'/cases/' + a.case_id}>Open case</Link>
                    </div>
                  </div>
                </article>
              ))}
              <Pagination page={data.page} size={20} total={data.total} onChange={(n) => update('page', String(n))} />
            </>
          ) : (
            <Empty title="No alerts in this view">
              Alerts appear when available evidence or a human escalation requires attention. Adjust the status filter
              to see resolved alerts.
            </Empty>
          )}
        </section>
        <aside className="panel alert-detail">
          <div className="panel-heading">
            <h2>Response workspace</h2>
            <Radio size={18} />
          </div>
          {selected ? (
            <div className="response-body">
              <span className="mono muted">{selected.case_id}</span>
              <h3>{selected.title}</h3>
              <Status value={selected.status} />
              <h4>Notification delivery</h4>
              {selected.notifications.map((n) => (
                <div className="delivery-row" key={n.id}>
                  <ShieldCheck size={16} />
                  <div>
                    <strong>
                      {statusLabel(n.channel)} · {statusLabel(n.status)}
                    </strong>
                    <p>{n.detail}</p>
                  </div>
                </div>
              ))}
              <ExternalNotification
                key={selected.id}
                alert={selected}
                delivery={delivery}
                onSent={() => {
                  setSelected(null);
                  reload();
                  notify('Provider accepted the notification; recipient delivery is unconfirmed.');
                }}
              />
              <h4>Response history</h4>
              {selected.history.map((h) => (
                <div className="response-history" key={h.id}>
                  <strong>
                    {statusLabel(h.action)} <span className="muted">· {h.author || 'System'}</span>
                  </strong>
                  <p>{h.reason}</p>
                  <small>{dateTime(h.created_at)}</small>
                </div>
              ))}
              {selected.status !== 'resolved' && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setConfirm(true);
                  }}
                >
                  <h4>Record next action</h4>
                  <label>
                    Action
                    <select value={action} onChange={(e) => setAction(e.target.value)}>
                      <option value="acknowledge" disabled={selected.status !== 'open'}>
                        Acknowledge
                      </option>
                      <option value="assign">Assign responder</option>
                      <option value="escalate">Escalate locally</option>
                      <option value="resolve" disabled={selected.status === 'open'}>
                        Resolve
                      </option>
                    </select>
                  </label>
                  {action === 'assign' && (
                    <label>
                      Responder
                      <select required value={assigned} onChange={(e) => setAssigned(e.target.value)}>
                        <option value="">Select responder</option>
                        {team?.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <label>
                    Response rationale
                    <textarea
                      required
                      minLength={10}
                      maxLength={2000}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      rows={3}
                      placeholder="What action was taken, and why?"
                    />
                  </label>
                  {err && <ErrorPanel message={err} />}
                  <button className="button full" disabled={busy}>
                    Review response
                    <ArrowRight size={15} />
                  </button>
                </form>
              )}
            </div>
          ) : (
            <Empty title="Select an alert">
              Open a response log to acknowledge, assign, escalate, or resolve an alert.
            </Empty>
          )}
        </aside>
      </div>
      <Confirm
        open={confirm}
        title="Record this alert response?"
        onClose={() => setConfirm(false)}
        onConfirm={save}
        busy={busy}
      >
        <p>
          <strong>{statusLabel(action)}</strong> · {selected?.case_id}
        </p>
        <p className="confirm-reason">{reason}</p>
        <p>This updates the local response log. It does not dispatch emergency services.</p>
      </Confirm>
    </>
  );
}
