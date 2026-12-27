import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowRight,
  BellRing,
  ChevronRight,
  CircleAlert,
  ClipboardCheck,
  FileStack,
  Filter,
  RefreshCw,
  Search,
  Upload,
} from 'lucide-react';
import {
  CaseTable,
  Empty,
  ErrorPanel,
  PageTitle,
  Pagination,
  Panel,
  Skeleton,
  SyncStatus,
  useResource,
} from '../components';
import { Case, Page, TeamMember, pakistanDay, risks, statusLabel } from '../types';
import { useApp } from '../main';

interface DashboardData {
  total: number;
  awaiting_review: number;
  active_alerts: number;
  failed: number;
  incomplete: number;
  distribution: Record<string, number>;
  trend: { date: string; total: number; review: number }[];
  recent: Case[];
  alerts: { id: string }[];
  processing_seconds: number | null;
  processing_samples: number;
}
const daysAgo = (days: number) => pakistanDay(new Date(Date.now() - days * 86400000));

export function Dashboard() {
  const { user } = useApp();
  const responds = ['admin', 'supervisor', 'responder'].includes(user.role);
  const [since, setSince] = useState(''),
    [location, setLocation] = useState('');
  const { data, error, loading, reload, updatedAt } = useResource<DashboardData>(
    `/dashboard?since=${since}&location=${encodeURIComponent(location)}`,
    10000,
  );
  const max = Math.max(1, ...(data?.trend || []).map((d) => d.total));
  return (
    <>
      <PageTitle
        title="Operations overview"
        description="A clear view of the cases, evidence, and safety concerns that need you."
      >
        <button className="button secondary" onClick={reload}>
          <RefreshCw size={16} />
          Refresh
        </button>
        {user.role !== 'responder' && (
          <Link className="button" to="/capture">
            <Upload size={16} />
            Upload evidence
          </Link>
        )}
      </PageTitle>
      <div className="overview-toolbar">
        <div className="workspace-heading">
          <span className="live-dot" />
          Current workspace <SyncStatus updatedAt={updatedAt} error={error} />
          <span className="muted">/ Role-scoped records</span>
        </div>
        <div className="inline-filters">
          <label className="sr-only" htmlFor="dashboard-location">
            Filter by location
          </label>
          <input
            id="dashboard-location"
            placeholder="Filter location…"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
          <label className="sr-only" htmlFor="dashboard-since">
            Cases since
          </label>
          <select id="dashboard-since" value={since} onChange={(e) => setSince(e.target.value)}>
            <option value="">All time</option>
            <option value={daysAgo(7)}>Last 7 days</option>
            <option value={daysAgo(30)}>Last 30 days</option>
          </select>
        </div>
      </div>
      {error && <ErrorPanel message={error} retry={reload} />}{' '}
      {loading ? (
        <Skeleton />
      ) : (
        data && (
          <>
            <div className="metrics">
              {[
                {
                  label: 'Total cases',
                  value: data.total,
                  icon: FileStack,
                  detail: 'Visible to your role',
                  to: '/cases',
                },
                {
                  label: 'Awaiting review',
                  value: data.awaiting_review,
                  icon: ClipboardCheck,
                  detail: 'Includes appeals & escalations',
                  to: '/cases?status=needs_review',
                },
                {
                  label: 'Active safety alerts',
                  value: data.active_alerts,
                  icon: BellRing,
                  detail: 'Awaiting response or resolution',
                  to: responds ? '/alerts' : '/cases',
                },
                {
                  label: 'Incomplete analysis',
                  value: data.incomplete,
                  icon: CircleAlert,
                  detail: `${data.failed} processing failures`,
                  to: '/health',
                },
              ].map((m) => (
                <Link className="metric" to={m.to} key={m.label}>
                  <div>
                    <span>{m.label}</span>
                    <m.icon size={18} />
                  </div>
                  <strong>{m.value.toString().padStart(2, '0')}</strong>
                  <p>
                    {m.detail}
                    <ChevronRight size={14} />
                  </p>
                </Link>
              ))}
            </div>
            {data.alerts.length > 0 && (
              <div className="attention-banner">
                <BellRing size={21} />
                <div>
                  <strong>
                    {data.active_alerts} active alert{data.active_alerts !== 1 ? 's' : ''} need
                    {data.active_alerts === 1 ? 's' : ''} human attention
                  </strong>
                  <p>
                    {responds
                      ? 'Review supporting evidence and record the response. External dispatch is unavailable.'
                      : 'A supervisor will review the evidence. You can follow progress in each case.'}
                  </p>
                </div>{' '}
                <Link to={responds ? '/alerts' : '/cases'}>
                  {responds ? 'Open alert center' : 'Open cases'}
                  <ArrowRight size={16} />
                </Link>
              </div>
            )}
            <div className="chart-grid">
              <Panel title="Case activity" action={<span className="muted">Past 7 days</span>}>
                <div className="chart-legend">
                  <span>
                    <i className="legend-swatch teal" />
                    All cases
                  </span>
                  <span>
                    <i className="legend-swatch amber" />
                    Flagged for review
                  </span>
                </div>
                <div className="bar-chart" aria-label="Cases by day">
                  {data.trend.map((day) => (
                    <div className="chart-column" key={day.date}>
                      <div className="bars">
                        <Link
                          to={'/cases?since=' + day.date}
                          className="bar all"
                          style={{ height: `${(day.total / max) * 100}%`, minHeight: day.total ? 4 : 0 }}
                          aria-label={`${day.date}: ${day.total} cases`}
                          title={`${day.total} cases`}
                        >
                          <span>{day.total || ''}</span>
                        </Link>
                        <div
                          className="bar flagged"
                          style={{ height: `${(day.review / max) * 100}%`, minHeight: day.review ? 4 : 0 }}
                          title={`${day.review} flagged cases`}
                        />
                      </div>
                      <span className="chart-day">
                        {new Intl.DateTimeFormat('en', { weekday: 'short', timeZone: 'UTC' }).format(
                          new Date(day.date),
                        )}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="chart-footer">
                  Created cases, including labeled synthetic exercises.{' '}
                  <Link to="/cases">
                    Explore cases <ArrowRight size={14} />
                  </Link>
                </div>
              </Panel>
              <Panel title="Risk distribution" action={<span className="muted">{data.total} cases</span>}>
                <div className="risk-distribution">
                  {risks.map((label) => (
                    <Link to={'/cases?risk=' + encodeURIComponent(label)} key={label}>
                      <span className={`distribution-label risk-${label.toLowerCase().replaceAll(' ', '-')}`}>
                        <i />
                        {label}
                      </span>
                      <div className="distribution-track">
                        <div
                          className={'distribution-fill risk-' + label.toLowerCase().replaceAll(' ', '-')}
                          style={{ width: `${data.total ? (data.distribution[label] / data.total) * 100 : 0}%` }}
                        />
                      </div>
                      <strong>{data.distribution[label]}</strong>
                    </Link>
                  ))}
                </div>
                <p className="panel-footnote">Risk prioritizes review. It is not a probability of misconduct.</p>
              </Panel>
            </div>
            <Panel
              title="Recent cases"
              action={
                <Link className="text-link" to="/cases">
                  View all cases
                  <ArrowRight size={15} />
                </Link>
              }
            >
              {data.recent.length ? (
                <CaseTable cases={data.recent} compact />
              ) : (
                <Empty title="Your case workspace is ready">
                  Upload an authorized recording to begin. Records will appear here after they are received.
                </Empty>
              )}
            </Panel>
            <div className="overview-bottom">
              <div>
                <span className="live-dot" />
                <strong>Processing transparency</strong>
                <span>
                  {data.processing_samples
                    ? `${data.processing_seconds}s mean processing time · ${data.processing_samples} actual uploads`
                    : 'No completed upload measurements yet'}
                </span>
              </div>
              <Link to="/health">
                Model availability
                <ArrowRight size={15} />
              </Link>
            </div>
          </>
        )
      )}
    </>
  );
}

export function Cases() {
  const [params, setParams] = useSearchParams();
  const { user } = useApp();
  const [expanded, setExpanded] = useState(false);
  const { data, error, loading, reload, updatedAt } = useResource<Page<Case> & { page_size: number }>(
    '/cases?' + params.toString(),
    10000,
  );
  const { data: team } = useResource<TeamMember[]>(
    ['admin', 'supervisor', 'responder'].includes(user.role) ? '/team' : null,
  );
  const update = (key: string, value: string) => {
    const p = new URLSearchParams(params);
    if (value) p.set(key, value);
    else p.delete(key);
    if (key !== 'page') p.delete('page');
    setParams(p, { replace: true });
  };
  return (
    <>
      <PageTitle title="Case queue" description="Review the complete context. Prioritize what needs a human decision.">
        {user.role !== 'responder' && (
          <Link className="button" to="/capture">
            <Upload size={16} />
            Upload evidence
          </Link>
        )}
      </PageTitle>
      <Panel
        title="All cases"
        action={
          <div className="queue-status">
            <SyncStatus updatedAt={updatedAt} error={error} />
            <span className="count-label">{data?.total ?? '…'} records</span>
          </div>
        }
      >
        <div className="filter-bar">
          <div className="search-field">
            <Search size={17} />
            <input
              aria-label="Search case queue"
              placeholder="Search by title or case ID"
              value={params.get('q') || ''}
              onChange={(e) => update('q', e.target.value)}
            />
          </div>
          <select
            aria-label="Risk filter"
            value={params.get('risk') || ''}
            onChange={(e) => update('risk', e.target.value)}
          >
            <option value="">All risk levels</option>
            {risks.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
          <select
            aria-label="Status filter"
            value={params.get('status') || ''}
            onChange={(e) => update('status', e.target.value)}
          >
            <option value="">All statuses</option>
            {[
              'needs_review',
              'awaiting_review',
              'processing',
              'confirmed',
              'dismissed',
              'escalated',
              'evidence_requested',
              'appealed',
              'deleted',
            ].map((s) => (
              <option key={s} value={s}>
                {statusLabel(s)}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort cases"
            value={params.get('sort') || 'risk'}
            onChange={(e) => update('sort', e.target.value)}
          >
            <option value="risk">Highest risk first</option>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
          </select>
          <button
            className={'button secondary ' + (expanded ? 'selected' : '')}
            onClick={() => setExpanded(!expanded)}
            aria-expanded={expanded}
          >
            <Filter size={15} />
            Filters
          </button>
        </div>
        {expanded && (
          <div className="advanced-filters">
            <label>
              Location
              <input
                value={params.get('location') || ''}
                onChange={(e) => update('location', e.target.value)}
                placeholder="City or area"
              />
            </label>
            <label>
              Category
              <select value={params.get('category') || ''} onChange={(e) => update('category', e.target.value)}>
                <option value="">All categories</option>
                {[
                  'interaction',
                  'traffic',
                  'payment',
                  'coercion',
                  'officer_safety',
                  'violence',
                  'weapon',
                  'gesture',
                  'procedure',
                ].map((c) => (
                  <option key={c} value={c}>
                    {statusLabel(c)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Created since
              <input type="date" value={params.get('since') || ''} onChange={(e) => update('since', e.target.value)} />
            </label>
            {team && (
              <label>
                Assigned reviewer
                <select value={params.get('assigned') || ''} onChange={(e) => update('assigned', e.target.value)}>
                  <option value="">All reviewers</option>
                  {team.map((t) => (
                    <option value={t.id} key={t.id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        )}
        {params.size > 0 && (
          <div className="filter-summary">
            <span>Filters and sorting are saved in this URL.</span>
            <button onClick={() => setParams({})}>Clear filters</button>
          </div>
        )}
        {error ? (
          <ErrorPanel message={error} retry={reload} />
        ) : loading ? (
          <Skeleton />
        ) : data?.items.length ? (
          <>
            <CaseTable cases={data.items} />
            <Pagination
              page={data.page}
              total={data.total}
              size={data.page_size}
              onChange={(n) => update('page', String(n))}
            />
          </>
        ) : params.size > 0 ? (
          <Empty
            title="No cases match these filters"
            action={
              <button className="button secondary" onClick={() => setParams({})}>
                Clear filters
              </button>
            }
          >
            Try a broader search, or clear the filters to see every case you can open.
          </Empty>
        ) : (
          <Empty title="No cases yet">
            {user.role === 'responder'
              ? 'Escalated cases and safety alerts will appear here.'
              : 'Upload an authorized recording to create the first case.'}
          </Empty>
        )}
      </Panel>
    </>
  );
}
