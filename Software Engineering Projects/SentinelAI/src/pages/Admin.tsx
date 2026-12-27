import { SearchJobs, type SearchJob } from './SearchJobs';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Activity,
  CheckCircle2,
  CircleAlert,
  Cpu,
  Database,
  Monitor,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import {
  Confirm,
  Empty,
  ErrorPanel,
  Notice,
  PageTitle,
  Pagination,
  Panel,
  ReasonDialog,
  Skeleton,
  Status,
  useResource,
} from '../components';
import { api, post } from '../api';
import { AuditEntry, Page, Role, User, dateTime, roleNames, statusLabel } from '../types';
import { useApp } from '../main';
import Maintenance from './Maintenance';

interface HealthData {
  database: string;
  worker: string;
  transport: string;
  database_encryption: string;
  capabilities: { name: string; status: string; detail: string }[];
  jobs: {
    id: string;
    case_id: string;
    title: string;
    status: string;
    attempts: number;
    updated_at: string;
    processing_error: string | null;
  }[];
  search_jobs: SearchJob[];
}
interface AuditPage extends Page<AuditEntry & { resource: string; metadata: string; entry_hash: string }> {
  integrity: { valid: boolean; entries: number };
}
interface Device {
  id: string;
  name: string;
  identifier: string;
  status: string;
  created_at: string;
}
interface Retention {
  days: number;
  quarantine_days: number;
  preserve_original: boolean;
}
type Threshold = 'low' | 'ambiguous' | 'high' | 'emergency';
type Categories = { languages: string[]; gestures: string[] };
interface Policies {
  retention: { version: number; value: Retention };
  thresholds: { version: number; value: Record<Threshold, number> };
  categories: { version: number; value: Categories };
}
interface RetentionPreview {
  cases: { id: string; title: string }[];
  quarantined_originals: number;
}
const thresholds: Threshold[] = ['low', 'ambiguous', 'high', 'emergency'];
const sections = [
  { id: 'users', label: 'Users & roles', Icon: Users },
  { id: 'devices', label: 'Capture devices', Icon: Monitor },
  { id: 'policies', label: 'Privacy & retention', Icon: ShieldCheck },
  { id: 'models', label: 'Processing policy', Icon: SlidersHorizontal },
];

export function Health() {
  const { data, error, loading, reload } = useResource<HealthData>('/health');
  return (
    <>
      <PageTitle title="System health" description="What is running, what is missing, and what requires attention.">
        <button className="button secondary" onClick={reload}>
          <RefreshCw size={16} />
          Refresh status
        </button>
      </PageTitle>
      {error ? (
        <ErrorPanel message={error} retry={reload} />
      ) : loading ? (
        <Skeleton />
      ) : (
        data && (
          <>
            <div className="health-strip">
              <div>
                <Database size={22} />
                <span>
                  Database<strong>{statusLabel(data.database)}</strong>
                </span>
              </div>
              <div>
                <Cpu size={22} />
                <span>
                  Processing worker<strong>{statusLabel(data.worker)}</strong>
                </span>
              </div>
              <div>
                <ShieldCheck size={22} />
                <span>
                  Evidence storage<strong>Encrypted media</strong>
                </span>
              </div>
            </div>
            <Notice tone="warning">
              <strong>Deployment boundary.</strong> {data.transport} {data.database_encryption}
            </Notice>
            <Panel title="Processing capabilities">
              <div className="capability-list">
                {data.capabilities.map((c) => (
                  <div className="capability" key={c.name}>
                    <span className={'capability-icon ' + (c.status === 'available' ? 'available' : '')}>
                      {c.status === 'available' ? <CheckCircle2 size={19} /> : <CircleAlert size={19} />}
                    </span>
                    <div>
                      <h3>{c.name}</h3>
                      <p>{c.detail}</p>
                    </div>
                    <Status value={c.status} />
                  </div>
                ))}
              </div>
            </Panel>
            <SearchJobs jobs={data.search_jobs} />
            <Panel title="Recent processing jobs" className="section-gap">
              {data.jobs.length ? (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Case</th>
                        <th>Job status</th>
                        <th>Attempts</th>
                        <th>Last update</th>
                        <th>Diagnostic</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.jobs.map((j) => (
                        <tr key={j.id}>
                          <td>
                            <Link className="case-title" to={'/cases/' + j.case_id}>
                              {j.title}
                            </Link>
                            <small className="table-sub mono">{j.case_id}</small>
                          </td>
                          <td>
                            <Status value={j.status} />
                          </td>
                          <td>{j.attempts}</td>
                          <td>{dateTime(j.updated_at)}</td>
                          <td>{j.processing_error || 'No error recorded'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty title="No processing jobs yet">
                  Synthetic fixtures do not pretend to be inference jobs. Upload an authorized recording to exercise the
                  real pipeline.
                </Empty>
              )}
            </Panel>
          </>
        )
      )}
    </>
  );
}

export function Audit() {
  const [params, setParams] = useSearchParams();
  const { data, error, loading, reload } = useResource<AuditPage>('/admin/audit?' + params);
  function update(key: string, value: string) {
    const p = new URLSearchParams(params);
    if (value) p.set(key, value);
    else p.delete(key);
    if (key !== 'page') p.delete('page');
    setParams(p, { replace: true });
  }
  return (
    <>
      <PageTitle title="Audit trail" description="Trace sensitive access, policy changes, and human decisions.">
        <button className="button secondary" onClick={reload}>
          <RefreshCw size={16} />
          Verify & refresh
        </button>
      </PageTitle>
      <Notice>
        <strong>Protected, append-only ledger.</strong> Application routes do not edit or delete audit entries, and
        database triggers reject changes. A keyed hash chain detects tampering. A host administrator can still alter the
        database or keys; this is not immutable storage.
      </Notice>
      <Panel
        title="Recorded events"
        action={
          data && (
            <span className={'integrity ' + (data.integrity.valid ? 'valid' : 'invalid')}>
              <ShieldCheck size={15} />
              {data.integrity.valid ? `Chain verified · ${data.integrity.entries} entries` : 'Integrity check failed'}
            </span>
          )
        }
      >
        <div className="filter-bar">
          <div className="search-field">
            <Search size={17} />
            <input
              aria-label="Search audit events"
              placeholder="Search action or resource ID"
              value={params.get('q') || ''}
              onChange={(e) => update('q', e.target.value)}
            />
          </div>
        </div>
        {error ? (
          <ErrorPanel message={error} retry={reload} />
        ) : loading ? (
          <Skeleton />
        ) : (
          data && (
            <>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Sequence</th>
                      <th>Action / resource</th>
                      <th>Actor</th>
                      <th>Timestamp</th>
                      <th>Integrity</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((a) => (
                      <tr key={a.seq}>
                        <td className="mono">#{a.seq}</td>
                        <td>
                          <strong>{a.action}</strong>
                          <small className="table-sub mono">{a.resource}</small>
                          <details className="audit-metadata">
                            <summary>Event details</summary>
                            <pre>{JSON.stringify(JSON.parse(a.metadata), null, 2)}</pre>
                          </details>
                        </td>
                        <td>{a.author || 'System'}</td>
                        <td>{dateTime(a.created_at)}</td>
                        <td className="mono muted" title={a.entry_hash}>
                          {a.entry_hash.slice(0, 12)}…
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination page={data.page} size={30} total={data.total} onChange={(n) => update('page', String(n))} />
            </>
          )
        )}
      </Panel>
    </>
  );
}

export function Admin() {
  const [params, setParams] = useSearchParams();
  const tab = params.get('tab') || 'users';
  return (
    <>
      <PageTitle
        title="Administration"
        description="Manage access, capture devices, and the policies that govern review."
      />
      <div className="admin-tabs tabs" role="group" aria-label="Administration sections">
        {sections.map(({ id, label, Icon }) => (
          <button
            key={id}
            aria-pressed={tab === id}
            className={tab === id ? 'active' : ''}
            onClick={() => setParams({ tab: id })}
          >
            <Icon size={16} />
            {label}
          </button>
        ))}
      </div>
      {tab === 'users' ? (
        <UserAdmin />
      ) : tab === 'devices' ? (
        <DeviceAdmin />
      ) : tab === 'phrases' ? (
        <PhraseAdmin />
      ) : tab === 'models' ? (
        <PolicyAdmin mode="models" />
      ) : (
        <PolicyAdmin mode="privacy" />
      )}
    </>
  );
}

function UserAdmin() {
  const { notify } = useApp();
  const { data, error, loading, reload } = useResource<User[]>('/admin/users');
  const [adding, setAdding] = useState(false),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState(''),
    [editing, setEditing] = useState<User | null>(null),
    [role, setRole] = useState<Role>('citizen'),
    [active, setActive] = useState(true),
    [reason, setReason] = useState(''),
    [confirm, setConfirm] = useState(false);
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      body = Object.fromEntries(new FormData(form));
    setBusy(true);
    setErr('');
    try {
      await post('/admin/users', body);
      form.reset();
      setAdding(false);
      notify('Account created. Share the initial password through your authorized process.');
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function update() {
    if (!editing) return;
    setBusy(true);
    setErr('');
    try {
      await api('/admin/users/' + editing.id, { method: 'PATCH', body: JSON.stringify({ role, active, reason }) });
      notify('User access updated; existing sessions revoked.');
      setEditing(null);
      setConfirm(false);
      reload();
    } catch (e) {
      setErr((e as Error).message);
      setConfirm(false);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel
      title="Users & access"
      action={
        <button className="button" onClick={() => setAdding(!adding)}>
          <Plus size={16} />
          {adding ? 'Close form' : 'Create account'}
        </button>
      }
    >
      {adding && (
        <form className="admin-form" onSubmit={create}>
          <h3>New local account</h3>
          <div className="form-grid">
            <label>
              Full name
              <input name="name" required minLength={2} maxLength={100} />
            </label>
            <label>
              Email
              <input type="email" name="email" required />
            </label>
            <label>
              Role
              <select name="role">
                {Object.entries(roleNames).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Initial password
              <input
                type="password"
                name="password"
                required
                minLength={12}
                maxLength={128}
                autoComplete="new-password"
              />
            </label>
          </div>
          <p className="field-help">
            At least 12 characters. Passwords are hashed on the server. This build does not email credentials.
          </p>
          <button className="button" disabled={busy}>
            Create account
          </button>
        </form>
      )}
      {err && <ErrorPanel message={err} />}{' '}
      {error ? (
        <ErrorPanel message={error} retry={reload} />
      ) : loading ? (
        <Skeleton />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>User</th>
                <th>Role</th>
                <th>Account type</th>
                <th>Status</th>
                <th>Manage</th>
              </tr>
            </thead>
            <tbody>
              {data?.map((u) => (
                <tr key={u.id}>
                  <td>
                    <strong>{u.name}</strong>
                    <small className="table-sub">{u.email}</small>
                  </td>
                  <td>{roleNames[u.role]}</td>
                  <td>{u.demo ? 'Fixed demo persona' : 'Local account'}</td>
                  <td>
                    <Status value={u.active ? 'active' : 'inactive'} />
                  </td>
                  <td>
                    <button
                      className="button small secondary"
                      disabled={u.demo}
                      title={
                        u.demo
                          ? 'Demo personas are fixed; create a local account to test role changes.'
                          : 'Edit account access'
                      }
                      onClick={() => {
                        setEditing(u);
                        setRole(u.role);
                        setActive(!!u.active);
                        setReason('');
                      }}
                    >
                      Edit access
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && (
        <form
          className="admin-form"
          onSubmit={(e) => {
            e.preventDefault();
            setConfirm(true);
          }}
        >
          <h3>Edit access · {editing.name}</h3>
          <div className="form-grid">
            <label>
              Role
              <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                {Object.entries(roleNames).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Status
              <select value={active ? 'active' : 'inactive'} onChange={(e) => setActive(e.target.value === 'active')}>
                <option>active</option>
                <option>inactive</option>
              </select>
            </label>
          </div>
          <label>
            Reason
            <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={10} required />
          </label>
          <div className="form-actions">
            <button type="button" className="button secondary" onClick={() => setEditing(null)}>
              Cancel
            </button>
            <button className="button">Review changes</button>
          </div>
        </form>
      )}
      <Confirm
        open={confirm}
        title="Change this user's access?"
        onClose={() => setConfirm(false)}
        onConfirm={update}
        busy={busy}
      >
        <p>
          {editing?.name} will have the role <strong>{roleNames[role]}</strong> and be{' '}
          <strong>{active ? 'active' : 'inactive'}</strong>.
        </p>
        <p>Existing sessions will be revoked.</p>
        <p>{reason}</p>
      </Confirm>
    </Panel>
  );
}

function DeviceAdmin() {
  const { notify } = useApp();
  const { data, error, loading, reload } = useResource<Device[]>('/admin/devices');
  const [err, setErr] = useState(''),
    [busy, setBusy] = useState(false),
    [revoking, setRevoking] = useState<Device | null>(null),
    [revokeError, setRevokeError] = useState('');
  async function revoke(reason: string) {
    setBusy(true);
    setRevokeError('');
    try {
      await post(`/admin/devices/${revoking?.id}/revoke`, { reason });
      notify('Device registration revoked.');
      setRevoking(null);
      reload();
    } catch (e) {
      setRevokeError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    setErr('');
    try {
      await post('/admin/devices', Object.fromEntries(new FormData(form)));
      form.reset();
      notify('Capture device registered.');
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Notice>
        <strong>Capture registry.</strong> This records device ownership and status. Hardware pairing, live CCTV, device
        certificates, and remote camera control are not implemented.
      </Notice>
      <Panel title="Register a capture device">
        <form className="admin-form" onSubmit={add}>
          <div className="form-grid">
            <label>
              Device name
              <input name="name" required minLength={2} maxLength={100} placeholder="Consented role-play camera 1" />
            </label>
            <label>
              Asset identifier
              <input
                name="identifier"
                required
                minLength={3}
                maxLength={100}
                pattern="[A-Za-z0-9_.\-]+"
                placeholder="CAM-001"
              />
            </label>
          </div>
          <button className="button" disabled={busy}>
            <Plus size={16} />
            Register device
          </button>
          {err && <ErrorPanel message={err} />}
        </form>
      </Panel>
      <Panel title="Registered devices" className="section-gap">
        {error ? (
          <ErrorPanel message={error} retry={reload} />
        ) : loading ? (
          <Skeleton />
        ) : data?.length ? (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Device</th>
                  <th>Asset ID</th>
                  <th>Status</th>
                  <th>Registered</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {data.map((d) => (
                  <tr key={d.id}>
                    <td>{d.name}</td>
                    <td className="mono">{d.identifier}</td>
                    <td>
                      <Status value={d.status} />
                    </td>
                    <td>{dateTime(d.created_at)}</td>
                    <td>
                      <button
                        className="button small secondary"
                        disabled={d.status === 'revoked'}
                        onClick={() => {
                          setRevokeError('');
                          setRevoking(d);
                        }}
                      >
                        Revoke registration
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="No capture devices registered">
            {' '}
            Register the devices used for consent-based demonstrations to maintain an inventory.
          </Empty>
        )}
      </Panel>
      <ReasonDialog
        open={!!revoking}
        title="Revoke this device registration?"
        label="Revoke registration"
        busy={busy}
        error={revokeError}
        onClose={() => setRevoking(null)}
        onConfirm={revoke}
      >
        <p>
          <strong>{revoking?.name}</strong> will be marked as revoked. Its record stays in the registry.
        </p>
      </ReasonDialog>
    </>
  );
}

function PhraseAdmin() {
  return (
    <Notice>
      Audio phrase detection has been removed. Historical library records remain available through the administrator
      audit/API; they do not affect new cases.
    </Notice>
  );
}

function PolicyAdmin({ mode }: { mode: 'privacy' | 'models' }) {
  const { notify } = useApp();
  const { data, error, loading, reload } = useResource<Policies>('/admin/settings');
  const { data: preview, reload: reloadPreview } = useResource<RetentionPreview>('/admin/retention-preview');
  const [retention, setRetention] = useState<Retention | null>(null),
    [limits, setLimits] = useState<Record<Threshold, number> | null>(null),
    [categoryDraft, setCategoryDraft] = useState<Categories | null>(null),
    [reason, setReason] = useState(''),
    [otherReason, setOtherReason] = useState(''),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState(''),
    [confirm, setConfirm] = useState(false),
    [operation, setOperation] = useState<'save' | 'purge' | 'categories'>('save');
  const key = mode === 'privacy' ? 'retention' : 'thresholds';
  useEffect(() => {
    if (data) {
      setRetention(data.retention.value);
      setLimits(data.thresholds.value);
      setCategoryDraft(data.categories.value);
      setReason('');
      setOtherReason('');
    }
  }, [data]);
  const values = { retention, thresholds: limits, categories: categoryDraft };
  async function save() {
    if (!data) return;
    setBusy(true);
    setErr('');
    try {
      if (operation === 'purge') {
        const result = await post<{ deleted_cases: number; deleted_originals: number }>('/admin/retention-run', {
          reason: otherReason,
        });
        setOtherReason('');
        notify(
          `Retention run completed: ${result.deleted_cases} cases and ${result.deleted_originals} quarantined originals deleted.`,
        );
        reloadPreview();
      } else {
        const setting = operation === 'categories' ? 'categories' : key;
        await api('/admin/settings/' + setting, {
          method: 'PUT',
          body: JSON.stringify({
            value: values[setting],
            version: data[setting].version,
            reason: operation === 'categories' ? otherReason : reason,
          }),
        });
        notify('Policy saved. Historical assessments are unchanged.');
        reload();
        reloadPreview();
      }
      setConfirm(false);
    } catch (e) {
      setErr((e as Error).message);
      setConfirm(false);
    } finally {
      setBusy(false);
    }
  }
  if (error) return <ErrorPanel message={error} retry={reload} />;
  if (loading || !data || !retention || !limits || !categoryDraft) return <Skeleton />;
  return (
    <>
      <Notice>
        <strong>Versioned policy changes.</strong> Your reason and the previous settings are audited. New thresholds
        apply only to future processing; historical scores and decisions are preserved.
      </Notice>
      <Panel
        title={mode === 'privacy' ? 'Evidence retention & privacy' : 'Visual review thresholds'}
        action={<span className="muted">Policy v{data[key].version}</span>}
      >
        <form
          className="admin-form"
          onSubmit={(e) => {
            e.preventDefault();
            setOperation('save');
            setConfirm(true);
          }}
        >
          {mode === 'privacy' ? (
            <>
              <div className="form-grid">
                <label>
                  Derived evidence retention (days)
                  <input
                    type="number"
                    min={1}
                    max={365}
                    required
                    value={retention.days}
                    onChange={(e) => setRetention({ ...retention, days: Number(e.target.value) })}
                  />
                </label>
                <label>
                  Failed-source quarantine (days)
                  <input
                    type="number"
                    min={1}
                    max={7}
                    required
                    value={retention.quarantine_days}
                    onChange={(e) => setRetention({ ...retention, quarantine_days: Number(e.target.value) })}
                  />
                </label>
              </div>
              <div className="policy-facts">
                <p>
                  <ShieldCheck size={17} />
                  <strong>Default privacy:</strong> Entire-frame blur and silent playback
                </p>
                <label className="consent">
                  <input
                    type="checkbox"
                    checked={!!retention.preserve_original}
                    onChange={(e) => setRetention({ ...retention, preserve_original: e.target.checked })}
                  />
                  <span>
                    Allow encrypted clear originals for case review when the submitter authorizes it. Only supervisors
                    and administrators can play them.
                  </span>
                </label>
                <p>
                  <Activity size={17} />
                  <strong>Retention execution:</strong> Manual runs or opt-in schedule below
                </p>
              </div>
              <p className="field-help">
                Successful processing deletes originals without clear-review consent. Turning this policy off
                immediately blocks original playback and makes retained originals eligible for removal at the next
                retention run, subject to legal holds. Failed encrypted sources are deleted on a manual or enabled
                scheduled retention run after the quarantine period. Legal holds exclude evidence from deletion.
              </p>
            </>
          ) : (
            <>
              <div className="form-grid four">
                {thresholds.map((k) => (
                  <label key={k}>
                    {statusLabel(k)} threshold
                    <input
                      type="number"
                      min={1}
                      max={100}
                      required
                      value={limits[k]}
                      onChange={(e) => setLimits({ ...limits, [k]: Number(e.target.value) })}
                    />
                  </label>
                ))}
              </div>
              <p className="field-help">
                New analysis uses visual indicators only. Experimental exchanges are routed to Ambiguous review; no
                audio-video fusion or automatic bribery confirmation runs. Historical fusion weights are preserved in
                older policy records.
              </p>
            </>
          )}
          <label>
            Reason for change
            <input
              required
              minLength={10}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Explain the operational reason for this policy change"
            />
          </label>
          {err && <ErrorPanel message={err} />}
          <button className="button" disabled={busy}>
            Review policy changes
          </button>
        </form>
      </Panel>
      {mode === 'privacy' ? (
        <Panel title="Retention preview" className="section-gap">
          <div className="admin-form">
            <p>
              <strong>{preview?.cases.length ?? 0}</strong> expired cases and{' '}
              <strong>{preview?.quarantined_originals ?? 0}</strong> source originals are currently eligible.
            </p>
            {preview?.cases.map((c) => (
              <p key={c.id}>
                <span className="mono">{c.id}</span> · {c.title}
              </p>
            ))}
            <Notice tone="warning">
              Deletion removes case media, transcripts, events, notes, and review text. Minimal case tombstones and
              audit entries remain. This cannot be undone through the application.
            </Notice>
            <label>
              Reason for deletion
              <input
                value={otherReason}
                minLength={10}
                onChange={(e) => setOtherReason(e.target.value)}
                placeholder="Required before a retention run"
              />
            </label>
            <div className="form-actions">
              <button className="button secondary" onClick={reloadPreview}>
                Refresh preview
              </button>
              <button
                className="button danger"
                disabled={
                  busy || otherReason.trim().length < 10 || !(preview?.cases.length || preview?.quarantined_originals)
                }
                onClick={() => {
                  setOperation('purge');
                  setConfirm(true);
                }}
              >
                Run retention deletion
              </button>
            </div>
          </div>
        </Panel>
      ) : (
        <Panel title="Language & gesture categories" className="section-gap">
          <form
            className="admin-form"
            onSubmit={(e) => {
              e.preventDefault();
              setOperation('categories');
              setConfirm(true);
            }}
          >
            <p className="field-help">
              Taxonomy labels do not install or enable recognition models. Model availability is shown in System health.
            </p>
            <div className="form-grid">
              <label>
                Languages (one per line)
                <textarea
                  rows={6}
                  value={categoryDraft.languages.join('\n')}
                  onChange={(e) => setCategoryDraft({ ...categoryDraft, languages: e.target.value.split('\n') })}
                />
              </label>
              <label>
                Gesture categories (one per line)
                <textarea
                  rows={6}
                  value={categoryDraft.gestures.join('\n')}
                  onChange={(e) => setCategoryDraft({ ...categoryDraft, gestures: e.target.value.split('\n') })}
                />
              </label>
            </div>
            <label>
              Reason
              <input minLength={10} required value={otherReason} onChange={(e) => setOtherReason(e.target.value)} />
            </label>
            <button className="button secondary" disabled={busy}>
              Review category changes
            </button>
          </form>
        </Panel>
      )}
      {mode === 'privacy' && <Maintenance />}
      <Confirm
        open={confirm}
        title={operation === 'purge' ? 'Permanently delete expired evidence?' : 'Save this policy version?'}
        onClose={() => setConfirm(false)}
        onConfirm={save}
        busy={busy}
        label={operation === 'purge' ? 'Delete expired evidence' : 'Save policy'}
      >
        <p>{operation === 'save' ? reason : otherReason}</p>
        {operation === 'purge' ? (
          <p>Eligible records will be permanently purged according to the current policy. Audit records remain.</p>
        ) : (
          <pre className="policy-preview">
            {JSON.stringify(operation === 'categories' ? categoryDraft : values[key], null, 2)}
          </pre>
        )}
      </Confirm>
    </>
  );
}
