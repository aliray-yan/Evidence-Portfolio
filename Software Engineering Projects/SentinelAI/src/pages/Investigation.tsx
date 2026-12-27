import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileText,
  Flag,
  Info,
  MapPin,
  MessageSquare,
  Play,
  RefreshCw,
  ShieldCheck,
  UserRound,
  Video,
  VolumeX,
} from 'lucide-react';
import {
  Confirm,
  DownloadReport,
  Empty,
  ErrorPanel,
  Notice,
  Panel,
  ReasonDialog,
  RiskBadge,
  Skeleton,
  Source,
  Status,
  Unavailable,
  useResource,
  useTitle,
} from '../components';
import { Case, TeamMember, dateTime, evidenceScore, statusLabel, timecode } from '../types';
import { post } from '../api';
import { useApp } from '../main';
import { AnalysisDetails, PrivacyReview } from './AnalysisDetails';
import { ReadingGuide } from './ReadingGuide';
import { EvidenceSearch } from './EvidenceSearch';
import { PreservedFrame, StagedReference } from './PreservedFrame';
import { PeopleBoxes } from '../PeopleBoxes';

export default function Investigation() {
  const { id } = useParams();
  const location = useLocation();
  const { user, notify } = useApp();
  const { data: c, error, loading, reload } = useResource<Case>('/cases/' + id, 4000);
  const player = useRef<HTMLVideoElement>(null);
  const [position, setPosition] = useState(0),
    [tab, setTab] = useState('events'),
    [note, setNote] = useState(''),
    [busy, setBusy] = useState(false),
    [action, setAction] = useState(''),
    [reason, setReason] = useState(''),
    [assigned, setAssigned] = useState(''),
    [confirmation, setConfirmation] = useState(false),
    [decisionVersion, setDecisionVersion] = useState(0),
    [actionError, setActionError] = useState(''),
    [holding, setHolding] = useState(false),
    [holdError, setHoldError] = useState('');
  const [protectedCase, setProtectedCase] = useState(''),
    [moved, setMoved] = useState(''),
    [showPeople, setShowPeople] = useState(true);
  const resume = useRef<{ time: number; play: boolean } | null>(null);
  useTitle('Case ' + id);
  const reviewer = ['admin', 'supervisor'].includes(user.role);
  const { data: team } = useResource<TeamMember[]>(reviewer ? '/team' : null);
  useEffect(() => {
    setPosition(0);
    setMoved('');
    resume.current = null;
    setAction('');
    setNote('');
    setReason('');
    setActionError('');
  }, [id]);
  const seek = (seconds: number) => {
    if (player.current) {
      player.current.currentTime = seconds;
      setPosition(seconds);
      setMoved('Video moved to ' + timecode(seconds));
      player.current.scrollIntoView({
        behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        block: 'nearest',
      });
    } else notify('Media is unavailable; the event timestamp remains visible.');
  };
  function reference(ref: string) {
    const event = c?.events?.find((e) => e.id === ref);
    const segment = c?.segments?.find((s) => s.id === ref);
    const evidence = c?.evidence?.find((e) => e.id === ref);
    if (!event && !segment && !evidence) {
      notify('This source has no position in the video.');
      return;
    }
    seek(event?.start ?? segment?.start ?? evidence?.start ?? 0);
  }
  // Changing between the clear and protected copies keeps the reviewer at the same moment.
  function switchCopy(target: string) {
    const v = player.current;
    resume.current = v ? { time: v.currentTime, play: !v.paused } : null;
    setActionError('');
    setProtectedCase(target);
  }
  function restore() {
    const v = player.current,
      r = resume.current;
    resume.current = null;
    if (!v || !r) return;
    v.currentTime = Math.min(r.time, v.duration || r.time);
    if (r.play) v.play().catch(() => {});
  }
  async function decision() {
    if (!c) return;
    setBusy(true);
    setActionError('');
    try {
      await post(`/cases/${id}/review`, {
        action,
        reason,
        version: decisionVersion,
        ...(action === 'assign' ? { assigned_to: assigned } : {}),
      });
      notify('Decision saved to the case history.');
      setAction('');
      setReason('');
      setConfirmation(false);
      reload();
    } catch (e) {
      setActionError((e as Error).message);
      setConfirmation(false);
    } finally {
      setBusy(false);
    }
  }
  async function changeHold(why: string) {
    setBusy(true);
    setHoldError('');
    try {
      await post(`/cases/${id}/hold`, { enabled: !c?.legal_hold, reason: why });
      notify('Retention hold updated.');
      setHolding(false);
      reload();
    } catch (e) {
      setHoldError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setActionError('');
    try {
      await post(`/cases/${id}/notes`, { body: note });
      setNote('');
      notify('Investigation note saved.');
      reload();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (error && !c)
    return (
      <Unavailable
        title="Case unavailable"
        message={error}
        back="/cases"
        backLabel="Back to case queue"
        retry={reload}
      />
    );
  if (loading || !c) return <Skeleton />;
  const clearId = reviewer ? c.review_original_id : undefined;
  const clear = !!clearId && protectedCase !== c.id;
  const media = clear
    ? { id: clearId }
    : c.evidence?.find((e) => e.kind === (c.privacy_status === 'faces_reviewed' ? 'face_preview' : 'video'));
  const people = media && c.assessment.people?.frames?.length ? c.assessment.people : undefined;
  const complete = ['confirmed', 'dismissed'].includes(c.status);
  const canAppeal = ['citizen', 'officer'].includes(user.role) && c.owner_id === user.id && complete;
  const pending = ['queued', 'processing'].includes(c.processing_status);
  const reviewReady = !['processing', 'deleted'].includes(c.status);
  const canSupply = c.status === 'evidence_requested' && (reviewer || c.owner_id === user.id);
  return (
    <>
      <Link className="back-link" to={(location.state as { from?: string } | null)?.from || '/cases'}>
        <ArrowLeft size={15} />
        Back to case queue
      </Link>
      <div className="investigation-heading">
        <div>
          <div className="case-ident">
            <span className="mono">{c.id}</span>
            <Source synthetic={c.synthetic} testRecording={c.test_recording} />
            <Status value={c.status} />
          </div>
          <h1>{c.title}</h1>
          <div className="metadata-line">
            <span>
              <MapPin size={14} />
              {c.location || 'Location not provided'}
            </span>
            <span>
              <Clock3 size={14} />
              {dateTime(c.created_at)}
            </span>
            <span>
              <UserRound size={14} />
              {statusLabel(c.category)}
            </span>
          </div>
        </div>
        <DownloadReport id={c.id} />
      </div>
      {!!c.test_recording && (
        <Notice tone="warning">
          <strong>Synthetic or staged test recording.</strong> Analysis runs on the uploaded file, but this is not an
          operational incident. Test results do not establish real-world accuracy. External incident notifications are
          blocked.
        </Notice>
      )}
      {!!c.synthetic && (
        <Notice tone="warning">
          <strong>Synthetic scenario.</strong> Transcripts and observations are scripted. The replay is a timed title
          card, with no real encounter, audio, or model predictions.
        </Notice>
      )}
      {c.processing_status === 'partial' && (
        <Notice tone="warning">
          <strong>Partial analysis.</strong> Available evidence is ready for human review. Missing models are listed
          below; this case has not been cleared by the system.
        </Notice>
      )}
      {error && <ErrorPanel message={error} retry={reload} />}
      <p className="sr-only" role="status">
        {moved}
      </p>
      <div className="investigation-grid">
        <div className="evidence-column">
          <Panel
            title="Evidence player"
            action={
              <span className="subtle-label">
                <ShieldCheck size={14} />
                {clear ? 'Authorized original' : c.synthetic ? 'No real people' : statusLabel(c.privacy_status)}
              </span>
            }
          >
            <div className="video-wrap">
              {media ? (
                <video
                  ref={player}
                  controls
                  preload="metadata"
                  src={'/api/evidence/' + media.id}
                  onLoadedMetadata={restore}
                  onTimeUpdate={() => setPosition(player.current?.currentTime || 0)}
                  onError={() =>
                    setActionError('The video could not be loaded. Refresh the case or check media permissions.')
                  }
                  aria-label="Case evidence video"
                />
              ) : (
                <div className="video-empty">
                  <Video size={36} />
                  <strong>{pending ? 'Evidence is being processed' : 'No playable evidence available'}</strong>
                  <span>
                    {pending
                      ? 'The player will appear when privacy processing completes.'
                      : 'The source may be missing, failed, or expired.'}
                  </span>
                </div>
              )}
              {people && showPeople && <PeopleBoxes video={player} report={people} events={c.events} />}
            </div>
            <div className="player-foot">
              <span className="mono">
                {timecode(position)} <span>/ {timecode(c.duration || 0)}</span>
              </span>
              <span>
                {!clear && <VolumeX size={14} />}
                {clear
                  ? 'Original recording · reviewer access logged'
                  : c.synthetic
                    ? 'Silent synthetic fixture'
                    : c.privacy_status === 'faces_reviewed'
                      ? 'Silent copy · masking reviewed'
                      : 'Silent privacy copy · full-frame blur'}
              </span>
            </div>
            {people && (
              <div className="people-option">
                <label className="checkbox-row">
                  <input type="checkbox" checked={showPeople} onChange={(e) => setShowPeople(e.target.checked)} />
                  Show boxes around people at flagged moments
                </label>
                <p className="field-help">
                  Red marks a possible fight and amber a possible exchange. Boxes show where people were, not who did
                  what, and some people may be missed. They do not appear in full screen.
                </p>
              </div>
            )}
            {clearId ? (
              <button className="text-link" onClick={() => switchCopy(clear ? c.id : '')}>
                {clear ? 'Play privacy-protected copy' : 'Play clear original'}
              </button>
            ) : (
              reviewer &&
              media &&
              !c.synthetic && (
                <p className="field-help">
                  A clear case video is unavailable under this recording’s consent or retention settings.
                </p>
              )
            )}
            <div className="evidence-strip">
              {c.evidence
                ?.filter((e) => e.kind === 'frame')
                .map((e) => (
                  <button
                    key={e.id}
                    onClick={() => seek(e.start)}
                    aria-label={`Frame ${timecode(e.start)} · seek in evidence player`}
                  >
                    <img
                      src={'/api/evidence/' + e.id}
                      alt={c.synthetic ? 'Synthetic title-card frame' : 'Full-frame blurred evidence screenshot'}
                    />
                    <span>
                      Frame <b>{timecode(e.start)}</b>
                    </span>
                  </button>
                ))}
              {c.evidence
                ?.filter((e) => e.kind === 'clip')
                .map((e) => (
                  <a className="clip-link" key={e.id} href={'/api/evidence/' + e.id} target="_blank" rel="noreferrer">
                    <Play size={20} />
                    <span>
                      Open redacted excerpt
                      <small>
                        {timecode(e.start)}–{timecode(e.end ?? c.duration)}
                      </small>
                    </span>
                  </a>
                ))}
              {!c.evidence?.length && <span className="muted">Frames and excerpts are not available yet.</span>}
            </div>
          </Panel>
          {reviewer && c.staged_reference_available && <StagedReference caseId={c.id} />}
          {reviewer &&
            c.evidence
              ?.filter(
                (e) =>
                  e.kind === 'live_finding' &&
                  c.events?.some((event) => event.kind === 'visual_exchange' && event.references.includes(e.id)),
              )
              .map((e) => <PreservedFrame key={e.id} evidenceId={e.id} />)}
          <AnalysisDetails c={c} />
          {reviewer && <PrivacyReview key={c.id} c={c} reload={reload} />}
          <section className="panel evidence-detail">
            <div
              className="tabs"
              role="tablist"
              aria-label="Evidence details"
              onKeyDown={(e) => {
                const keys = ['transcript', 'events', 'summary', 'history'];
                let next = keys.indexOf(tab);
                if (e.key === 'ArrowRight') next = (next + 1) % keys.length;
                else if (e.key === 'ArrowLeft') next = (next + 3) % keys.length;
                else if (e.key === 'Home') next = 0;
                else if (e.key === 'End') next = keys.length - 1;
                else return;
                e.preventDefault();
                setTab(keys[next]);
                document.getElementById('tab-' + keys[next])?.focus();
              }}
            >
              {[
                ['transcript', 'Historical transcript'],
                ['events', 'Event timeline'],
                ['summary', 'Evidence summary'],
                ['history', 'Case history'],
              ].map(([value, label]) => (
                <button
                  key={value}
                  role="tab"
                  tabIndex={tab === value ? 0 : -1}
                  aria-selected={tab === value}
                  aria-controls={tab === value ? `panel-${value}` : undefined}
                  id={`tab-${value}`}
                  className={tab === value ? 'active' : ''}
                  onClick={() => setTab(value)}
                >
                  {label}
                  {value === 'events' && <span className="tab-count">{c.events?.length || 0}</span>}
                </button>
              ))}
            </div>
            <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
              {tab === 'transcript' && (
                <>
                  <div className="transcript-intro">
                    <span>
                      <FileText size={15} />
                      {c.segments?.length || 0} timestamped segments
                    </span>
                    <span>
                      {c.synthetic ? 'Authored scenario script' : 'Legacy ASR record · no new speech analysis'}
                    </span>
                  </div>
                  {c.segments?.length ? (
                    <div className="transcript-list">
                      {c.segments.map((s) => (
                        <button
                          className={'transcript-row ' + (position >= s.start && position < s.end ? 'playing' : '')}
                          key={s.id}
                          onClick={() => seek(s.start)}
                        >
                          <span className="timestamp">
                            {timecode(s.start)}
                            <Play size={10} />
                          </span>
                          <span>
                            <span className="speaker">
                              {s.speaker || 'Speaker unknown'}
                              <small>{s.language}</small>
                            </span>
                            <span className="transcript-text" dir="auto">
                              {s.text}
                            </span>
                          </span>
                          <span className="segment-source">{s.source === 'synthetic' ? 'Scripted' : 'ASR'}</span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <Empty title="No transcript available">
                      Audio analysis has been removed. New cases use video only; older transcripts are retained as
                      historical evidence.
                    </Empty>
                  )}
                </>
              )}
              {tab === 'events' && (
                <div className="timeline-list">
                  {c.events?.length ? (
                    c.events.map((e) => (
                      <article key={e.id} className="timeline-event">
                        <button
                          className="timestamp"
                          aria-label={`Go to ${timecode(e.start)} · ${e.title}`}
                          onClick={() => seek(e.start)}
                        >
                          {timecode(e.start)}
                          <Play size={10} />
                        </button>
                        <div>
                          <div className="event-heading">
                            <h3>{e.title}</h3>
                            <span className="source-label">
                              {e.source === 'synthetic' ? 'Simulated' : statusLabel(e.source)}
                            </span>
                          </div>
                          <p>{e.detail}</p>
                          <div className="event-refs">
                            {e.references.map((r) => (
                              <button key={r} onClick={() => reference(r)}>
                                Source · {r.slice(-6)}
                                <ArrowRight size={12} />
                              </button>
                            ))}
                            <span>{evidenceScore(e.confidence, e.kind, e.source, e.confidence_type)}</span>
                          </div>
                        </div>
                      </article>
                    ))
                  ) : (
                    <Empty title="No detected events">
                      Unavailable analysis does not establish that the interaction was safe or routine.
                    </Empty>
                  )}
                </div>
              )}
              {tab === 'summary' && (
                <div className="summary-body">
                  <Notice>
                    <strong>Traceable, deterministic summary.</strong> Every interpretation links to a persisted source.
                    No LLM has supplied additional facts.
                  </Notice>
                  <h3>Available artifacts</h3>
                  {c.summary?.observed.length ? (
                    c.summary.observed.map((item, i) => (
                      <p key={i}>
                        {item.text}{' '}
                        {item.references.map((r) => (
                          <button className="reference-link" key={r} onClick={() => reference(r)}>
                            Evidence {r.slice(-6)}
                          </button>
                        ))}
                      </p>
                    ))
                  ) : (
                    <p>No processed artifacts available.</p>
                  )}
                  <h3>{c.synthetic ? 'Simulated interpretations' : 'Model and rule interpretations'}</h3>
                  {c.summary?.interpretations.length ? (
                    c.summary.interpretations.map((item, i) => (
                      <div className="summary-item" key={i}>
                        <p>{item.text}</p>
                        <div>
                          {item.references.map((r) => (
                            <button key={r} className="reference-link" onClick={() => reference(r)}>
                              {r.startsWith('tr_') ? 'Transcript' : 'Event'} {r.slice(-6)}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))
                  ) : (
                    <p>No supported interpretation available.</p>
                  )}
                  <h3>Uncertainty & missing evidence</h3>
                  <p>{c.summary?.uncertainty}</p>
                  <ul>
                    {c.summary?.missing.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                  <h3>Human conclusions</h3>
                  {c.summary?.human_conclusions.length ? (
                    c.summary.human_conclusions.map((r) => (
                      <div className="summary-item" key={r.reference}>
                        <strong>
                          {statusLabel(r.action)} · {r.author}
                        </strong>
                        <p>{r.text}</p>
                        <small className="mono">{r.reference}</small>
                      </div>
                    ))
                  ) : (
                    <p>No human conclusion has been recorded.</p>
                  )}
                </div>
              )}
              {tab === 'history' && (
                <div className="history-body">
                  <h3>Review decisions</h3>
                  {c.reviews?.length ? (
                    c.reviews.map((r) => (
                      <article className="history-entry" key={r.id}>
                        <span className="history-icon">
                          <CheckCircle2 size={17} />
                        </span>
                        <div>
                          <strong>
                            {statusLabel(r.action)} <span className="muted">by {r.author}</span>
                          </strong>
                          <p>{r.reason}</p>
                          <small>
                            {dateTime(r.created_at)} · {statusLabel(r.from_status)} → {statusLabel(r.to_status)}
                          </small>
                        </div>
                      </article>
                    ))
                  ) : (
                    <p className="muted">No decisions recorded yet.</p>
                  )}
                  <h3>Access & audit history</h3>
                  <p className="field-help">
                    Latest 100 events. Protected against edits through application and database triggers;
                    tamper-evident, not infrastructure-immutable.
                  </p>
                  {c.audit?.map((a) => (
                    <div className="audit-line" key={a.seq}>
                      <span className="mono">#{a.seq}</span>
                      <strong>{a.action}</strong>
                      <span>{a.author || 'System'}</span>
                      <time>{dateTime(a.created_at)}</time>
                    </div>
                  ))}
                </div>
              )}
              {tab === 'summary' && !pending && c.status !== 'deleted' && c.processing_status !== 'failed' && (
                <div className="summary-body">
                  <EvidenceSearch
                    key={c.id + ':' + c.version}
                    caseId={c.id}
                    reference={(ref) => {
                      setTab(c.segments?.some((s) => s.id === ref) ? 'transcript' : 'events');
                      reference(ref);
                    }}
                  />
                </div>
              )}
              {tab === 'summary' && reviewer && c.status !== 'deleted' && (
                <div className="summary-body">
                  <ReadingGuide key={c.id} caseId={c.id} version={c.version} reference={reference} />
                </div>
              )}
            </div>
          </section>
          {(canSupply || !!c.related?.length) && (
            <Panel title="Related recordings">
              <div className="related-evidence">
                <p>
                  Additional recordings keep their own processing record. Review each linked source before deciding this
                  case.
                </p>
                {c.related?.map((r) => (
                  <div key={r.id} className="related-record">
                    <Link to={'/cases/' + r.id}>
                      {r.relation === 'parent' ? 'Requested by: ' : ''}
                      {r.title}
                    </Link>
                    <Status value={r.processing_status} />
                  </div>
                ))}
                {canSupply && (
                  <Link className="button secondary" to={'/capture?parent=' + encodeURIComponent(c.id)}>
                    Submit requested evidence
                  </Link>
                )}
              </div>
            </Panel>
          )}
          <Panel title="Investigation notes" action={<MessageSquare size={17} />}>
            <div className="notes-body">
              {c.notes?.map((n) => (
                <article className="note" key={n.id}>
                  <div>
                    <strong>{n.author}</strong>
                    <time>{dateTime(n.created_at)}</time>
                  </div>
                  <p>{n.body}</p>
                </article>
              ))}
              {!c.notes?.length && <p className="muted">Record observations, uncertainties, or follow-up questions.</p>}
              {c.status !== 'deleted' && (
                <form onSubmit={addNote}>
                  <label>
                    Add a note
                    <textarea
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Describe the evidence and the context that still needs review…"
                      minLength={5}
                      maxLength={4000}
                      required
                      rows={3}
                    />
                  </label>
                  <button className="button secondary" aria-disabled={busy}>
                    Save note
                  </button>
                </form>
              )}
            </div>
          </Panel>
        </div>
        <aside className="review-column" aria-label="Case review">
          <Panel title="Risk assessment" action={<Info size={16} />}>
            <div className="risk-overview">
              <RiskBadge label={c.risk_label} />
              <div className="score">
                {c.risk_score ?? '—'}
                <span>/ 100</span>
              </div>
              <p>
                Review priority score
                <br />
                <strong>{c.synthetic ? 'Based on simulated signals' : 'Based on available indicators'}</strong>
              </p>
            </div>
            <div className="contributions">
              {Object.entries(c.assessment.contributions || {}).map(([name, value]) => (
                <div key={name}>
                  <span>{statusLabel(name)}</span>
                  <strong>
                    {String(value)}
                    <small> pts</small>
                  </strong>
                </div>
              ))}
            </div>
            <p className="panel-footnote">
              Policy v{c.assessment.version || '—'} ·{' '}
              {c.assessment.limitations || 'Assessment pending. Missing evidence is not a normal result.'}
            </p>
          </Panel>
          <Panel title="Human review" action={<ShieldCheck size={17} />}>
            <div className="review-body">
              <p className="field-help">
                A decision records your assessment of this concern. It does not establish guilt or authorize
                enforcement.
              </p>
              {actionError && <ErrorPanel message={actionError} />}{' '}
              {reviewer && reviewReady ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setDecisionVersion(c.version);
                    setConfirmation(true);
                  }}
                >
                  <label>
                    Review action
                    <select
                      aria-label="Review action"
                      required
                      value={action}
                      onChange={(e) => setAction(e.target.value)}
                    >
                      <option value="" disabled>
                        Select an action
                      </option>
                      <option value="confirm" disabled={complete}>
                        Confirm concern
                      </option>
                      <option value="dismiss" disabled={complete}>
                        Dismiss with reason
                      </option>
                      <option value="escalate" disabled={complete}>
                        Escalate to control room
                      </option>
                      <option value="request_evidence" disabled={complete}>
                        Request additional evidence
                      </option>
                      <option value="assign">Assign reviewer</option>
                    </select>
                  </label>
                  {complete && (
                    <Notice>
                      A completed decision can be reopened by a participant appeal. Reviewer assignment remains
                      available.
                    </Notice>
                  )}
                  {action === 'assign' && (
                    <label>
                      Assign to
                      <select required value={assigned} onChange={(e) => setAssigned(e.target.value)}>
                        <option value="">Select reviewer</option>
                        {team
                          ?.filter((t) => ['admin', 'supervisor'].includes(t.role))
                          .map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                  <label>
                    Rationale
                    <textarea
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      required
                      minLength={10}
                      maxLength={4000}
                      rows={4}
                      placeholder="Explain your decision and reference relevant evidence…"
                    />
                  </label>
                  <button className="button full" disabled={busy || (complete && action !== 'assign')}>
                    <CheckCircle2 size={16} />
                    Review & submit
                  </button>
                </form>
              ) : canAppeal ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setAction('appeal');
                    setDecisionVersion(c.version);
                    setConfirmation(true);
                  }}
                >
                  <label>
                    Reason for appeal
                    <textarea
                      required
                      minLength={10}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      rows={4}
                      placeholder="Explain why this decision needs a second review."
                    />
                  </label>
                  <button className="button full">
                    <Flag size={16} />
                    Request independent re-review
                  </button>
                  <p className="field-help">A different authorized reviewer must decide your appeal.</p>
                </form>
              ) : (
                <Notice>
                  {!reviewReady
                    ? 'Review becomes available after processing finishes successfully.'
                    : 'Your role can inspect this case and add notes. Review decisions require a supervisor.'}
                </Notice>
              )}
            </div>
          </Panel>
          <Panel title="Processing record">
            <div className="processing-stages">
              {c.stages.map((s, i) => (
                <div key={s.name} className={'stage ' + s.status}>
                  <span>
                    {s.status === 'completed' ? (
                      <CheckCircle2 size={16} />
                    ) : s.status === 'running' ? (
                      <RefreshCw size={16} className="spin" />
                    ) : (
                      <span className="stage-number">{i + 1}</span>
                    )}
                  </span>
                  <div>
                    <strong>{s.name}</strong>
                    <small>{statusLabel(s.status)}</small>
                    {s.detail && <p>{s.detail}</p>}
                  </div>
                </div>
              ))}
            </div>
            {c.processing_error && (
              <div className="review-body">
                <ErrorPanel message={c.processing_error} />
                {c.can_retry ? (
                  <button
                    className="button secondary"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await post(`/cases/${id}/retry`);
                        notify('Processing queued for retry.');
                        reload();
                      } catch (e) {
                        setActionError((e as Error).message);
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <RefreshCw size={15} />
                    Retry processing
                  </button>
                ) : (
                  <p>The original is unavailable. Upload a new authorized recording.</p>
                )}
              </div>
            )}
          </Panel>
          {user.role === 'admin' && (
            <Panel title="Retention control">
              <div className="review-body">
                <p>
                  {c.legal_hold
                    ? 'This case is on hold and excluded from retention deletion.'
                    : 'The configured retention policy applies to this case.'}
                </p>
                <button
                  className="button secondary"
                  onClick={() => {
                    setHoldError('');
                    setHolding(true);
                  }}
                >
                  {c.legal_hold ? 'Release retention hold' : 'Place retention hold'}
                </button>
              </div>
            </Panel>
          )}
        </aside>
      </div>{' '}
      <ReasonDialog
        open={holding}
        title={c.legal_hold ? 'Release this retention hold?' : 'Place a retention hold?'}
        label={c.legal_hold ? 'Release hold' : 'Place hold'}
        busy={busy}
        error={holdError}
        onClose={() => setHolding(false)}
        onConfirm={changeHold}
      >
        <p>
          {c.legal_hold
            ? 'The configured retention policy will apply again, so expired evidence can be deleted.'
            : 'Evidence in this case will be kept until an administrator releases the hold.'}
        </p>
      </ReasonDialog>
      <Confirm
        open={confirmation}
        title={action === 'appeal' ? 'Request independent re-review?' : 'Record this review action?'}
        onClose={() => setConfirmation(false)}
        onConfirm={decision}
        busy={busy}
        label="Save to case history"
      >
        <p>
          <strong>{statusLabel(action)}</strong> · {c.id}
        </p>
        <p className="confirm-reason">{reason}</p>
        <p>
          This action will be attributed to your account and recorded in the protected audit trail.
          {action === 'escalate' ? ' A local control-room alert will be created. No external dispatch will occur.' : ''}
        </p>
      </Confirm>
    </>
  );
}
