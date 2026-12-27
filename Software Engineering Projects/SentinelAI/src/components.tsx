import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ArrowDown,
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  FileSearch,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api } from './api';
import { Case, dateTime, statusLabel } from './types';

/** Loads a resource and optionally refreshes it. A null path means this account has nothing to load. */
export function useResource<T>(path: string | null, interval = 0) {
  const [data, setData] = useState<T | null>(null),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true),
    [revision, setRevision] = useState(0),
    [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const shown = useRef<string | null>('');
  useEffect(() => {
    const abort = new AbortController();
    setError('');
    // Reloading the same records keeps them on screen, so focus, playback and scroll position survive a save.
    if (shown.current !== path) {
      shown.current = '';
      setLoading(true);
      setData(null);
      setUpdatedAt(null);
    }
    if (path === null) {
      setLoading(false);
      return;
    }
    let timer: number | undefined,
      pending = false;
    const load = async () => {
      if (pending || abort.signal.aborted) return;
      clearTimeout(timer);
      pending = true;
      try {
        const result = await api<T>(path, { signal: abort.signal });
        if (!abort.signal.aborted) {
          shown.current = path;
          setData(result);
          setError('');
          setUpdatedAt(Date.now());
        }
      } catch (e) {
        if (!abort.signal.aborted) setError((e as Error).message);
      } finally {
        pending = false;
        if (!abort.signal.aborted) {
          setLoading(false);
          if (interval)
            timer = window.setTimeout(() => {
              if (document.visibilityState !== 'hidden' && navigator.onLine) void load();
            }, interval);
        }
      }
    };
    const wake = () => {
      if (document.visibilityState !== 'hidden' && navigator.onLine) void load();
    };
    void load();
    if (interval) {
      document.addEventListener('visibilitychange', wake);
      window.addEventListener('online', wake);
      window.addEventListener('focus', wake);
    }
    return () => {
      abort.abort();
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', wake);
      window.removeEventListener('online', wake);
      window.removeEventListener('focus', wake);
    };
  }, [path, revision, interval]);
  return { data, error, loading, updatedAt, reload: () => setRevision((r) => r + 1) };
}
export function SyncStatus({ updatedAt, error }: { updatedAt: number | null; error: string }) {
  return (
    <span className="refresh-status" role="status">
      {error
        ? 'Updates paused · connection needs attention'
        : updatedAt
          ? `Updates every 10s · checked ${new Date(updatedAt).toLocaleTimeString()}`
          : 'Checking for updates…'}
    </span>
  );
}
export function RiskBadge({ label, score }: { label: string; score?: number | null }) {
  return (
    <span className={`badge risk-${label.toLowerCase().replaceAll(' ', '-')}`}>
      <span className="risk-dot" />
      {label}
      {score != null && <span className="badge-score">{score}</span>}
    </span>
  );
}
export function Status({ value }: { value: string }) {
  return <span className={`status status-${value}`}>{statusLabel(value)}</span>;
}
export function Source({ synthetic, testRecording }: { synthetic?: boolean; testRecording?: boolean }) {
  return testRecording ? (
    <span className="source-label">Test recording</span>
  ) : synthetic ? (
    <span className="source-label">Synthetic</span>
  ) : (
    <span className="source-label real">Uploaded</span>
  );
}
// The browser title and history omit user-written titles, which may contain personal details.
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title + ' | SentinelAI';
  }, [title]);
}
export function PageTitle({
  title,
  description,
  children,
  tabTitle,
}: {
  title: string;
  description: string;
  children?: ReactNode;
  tabTitle?: string;
}) {
  useTitle(tabTitle || title);
  return (
    <header className="page-title">
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      <div className="page-actions">{children}</div>
    </header>
  );
}
export function Empty({
  title = 'No records found',
  children,
  action,
}: {
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <FileSearch size={30} />
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  );
}
export function ErrorPanel({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="error-panel" role="alert">
      <CircleAlert size={20} />
      <div>
        <strong>Something needs attention</strong>
        <p>{message}</p>
      </div>
      {retry && (
        <button className="button secondary" onClick={retry}>
          <RefreshCw size={15} />
          Retry
        </button>
      )}
    </div>
  );
}
/** A page that cannot be shown: says why, under a real heading, with a way back. */
export function Unavailable({
  title,
  message,
  back,
  backLabel,
  retry,
}: {
  title: string;
  message: string;
  back: string;
  backLabel: string;
  retry?: () => void;
}) {
  return (
    <>
      <Link className="back-link" to={back}>
        <ChevronLeft size={15} />
        {backLabel}
      </Link>
      <header className="page-title">
        <h1>{title}</h1>
      </header>
      <ErrorPanel message={message} retry={retry} />
    </>
  );
}
export function Skeleton() {
  return (
    <div className="skeleton" aria-label="Loading records" role="status">
      <div />
      <div />
      <div />
      <div />
    </div>
  );
}
export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: string }) {
  return (
    <div className={`notice ${tone}`}>
      <ShieldCheck size={18} />
      <div>{children}</div>
    </div>
  );
}
export function Panel({
  title,
  children,
  action,
  className = '',
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-heading">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}
export function CaseTable({ cases, compact = false }: { cases: Case[]; compact?: boolean }) {
  const location = useLocation();
  return (
    <div className="table-scroll">
      <table className="case-table">
        <thead>
          <tr>
            <th>Case / interaction</th>
            <th>Risk assessment</th>
            {!compact && <th>Status</th>}
            <th>Location</th>
            {!compact && <th>Reviewer</th>}
            <th>
              <span className="sr-only">Open case</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {cases.map((c) => (
            <tr key={c.id}>
              <td>
                <Link
                  className="case-title"
                  to={'/cases/' + c.id}
                  state={{ from: location.pathname + location.search }}
                >
                  {c.title}
                </Link>
                <div className="table-meta">
                  <span className="mono">{c.id}</span>
                  <Source synthetic={c.synthetic} testRecording={c.test_recording} />
                  <span>{dateTime(c.created_at).split(',')[0]}</span>
                </div>
              </td>
              <td>
                <RiskBadge label={c.risk_label} score={c.risk_score} />
                {compact && <small className="table-sub">{statusLabel(c.status)}</small>}
              </td>
              {!compact && (
                <td>
                  <Status value={c.status} />
                </td>
              )}
              <td>{c.location || <span className="muted">Not provided</span>}</td>
              {!compact && <td>{c.assigned_name || 'Unassigned'}</td>}
              <td>
                <Link
                  className="icon-button"
                  to={'/cases/' + c.id}
                  state={{ from: location.pathname + location.search }}
                  aria-label={'Open ' + c.title}
                >
                  <ArrowRight size={17} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Pagination({
  page,
  total,
  size,
  onChange,
}: {
  page: number;
  total: number;
  size: number;
  onChange: (n: number) => void;
}) {
  return (
    <div className="pagination">
      <span>
        {total ? `${(page - 1) * size + 1}–${Math.min(page * size, total)} of ${total} records` : '0 records'}
      </span>
      <div>
        <button
          className="icon-button"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => onChange(page - 1)}
        >
          <ChevronLeft size={17} />
        </button>
        <span>Page {page}</span>
        <button
          className="icon-button"
          aria-label="Next page"
          disabled={page * size >= total}
          onClick={() => onChange(page + 1)}
        >
          <ChevronRight size={17} />
        </button>
      </div>
    </div>
  );
}
export function Confirm({
  open,
  title,
  children,
  onClose,
  onConfirm,
  busy = false,
  label = 'Confirm action',
  confirmDisabled = false,
  busyLabel = 'Saving…',
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  onConfirm: () => void;
  busy?: boolean;
  label?: string;
  confirmDisabled?: boolean;
  busyLabel?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (open && !ref.current?.open) ref.current?.showModal();
    if (!open && ref.current?.open) ref.current.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose();
      }}
    >
      <div className="dialog-head">
        <h2 id={titleId}>{title}</h2>
        <button disabled={busy} onClick={onClose} className="icon-button" aria-label="Close dialog">
          <X size={20} />
        </button>
      </div>
      <div className="dialog-body">{children}</div>
      <div className="dialog-actions">
        <button className="button secondary" disabled={busy} onClick={onClose}>
          Cancel
        </button>
        <button className="button" disabled={busy || confirmDisabled} onClick={onConfirm}>
          {busy ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />} {busy ? busyLabel : label}
        </button>
      </div>
    </dialog>
  );
}
/** Asks for the reason the audit trail requires before a sensitive change. */
export function ReasonDialog({
  open,
  title,
  label,
  children,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  open: boolean;
  title: string;
  label: string;
  children: ReactNode;
  busy: boolean;
  error?: string;
  onClose: () => void;
  onConfirm: (reason: string) => void;
}) {
  const [reason, setReason] = useState('');
  useEffect(() => {
    if (open) setReason('');
  }, [open]);
  return (
    <Confirm
      open={open}
      title={title}
      label={label}
      busy={busy}
      confirmDisabled={reason.trim().length < 10}
      onClose={onClose}
      onConfirm={() => onConfirm(reason.trim())}
    >
      {children}
      <label>
        Reason (at least 10 characters)
        <textarea rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      {error && <ErrorPanel message={error} />}
    </Confirm>
  );
}
export function DownloadReport({ id }: { id: string }) {
  return (
    <details className="report-menu">
      <summary className="button secondary">
        <ArrowDown size={16} />
        Export report
      </summary>
      <div className="dropdown">
        <a href={`/api/cases/${id}/report?format=html`}>Printable report (HTML)</a>
        <a href={`/api/cases/${id}/report?format=json`}>Structured evidence (JSON)</a>
        <p>Exports are permission checked and audited.</p>
      </div>
    </details>
  );
}
