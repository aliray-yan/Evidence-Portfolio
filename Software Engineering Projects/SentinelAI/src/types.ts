export type Role = 'citizen' | 'officer' | 'supervisor' | 'responder' | 'admin';
export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  demo: boolean;
  active: boolean;
}
export interface Stage {
  name: string;
  status: string;
  detail?: string;
  at?: string;
}
export interface Evidence {
  id: string;
  kind: string;
  mime: string;
  size: number;
  source: string;
  start: number;
  end: number | null;
  created_at: string;
}
export interface Segment {
  id: string;
  start: number;
  end: number;
  speaker?: string;
  language?: string;
  text: string;
  source: string;
}
export interface CaseEvent {
  id: string;
  start: number;
  end: number;
  kind: string;
  title: string;
  detail: string;
  confidence: number | null;
  confidence_type?: string;
  source: string;
  references: string[];
}
export interface Note {
  id: string;
  author: string;
  body: string;
  created_at: string;
}
export interface Review {
  id: string;
  author: string;
  action: string;
  reason: string;
  from_status: string;
  to_status: string;
  created_at: string;
}
export interface AuditEntry {
  seq: number;
  action: string;
  author: string | null;
  created_at: string;
}
export interface Summary {
  observed: { text: string; references: string[] }[];
  interpretations: { text: string; references: string[] }[];
  human_conclusions: { text: string; action: string; author: string; reference: string }[];
  uncertainty: string;
  missing: string[];
}
/** What one detector recorded about its run. Every field is optional because detectors differ. */
export interface DetectorReport {
  status?: string;
  scope?: string;
  version?: string;
  threshold?: number;
  elapsed_seconds?: number;
  sampled_frames?: number;
  sample_hz?: number;
  frames_with_hands?: number;
  frames_with_poses?: number;
  language?: string;
  segments?: number;
  speakers?: number;
  labeled_segments?: number;
  analyzed_windows?: number;
  window_seconds?: number;
  warnings?: unknown[];
}
export interface PeopleReport extends DetectorReport {
  frames: { seconds: number; people: { id: number; score: number; xyxy: [number, number, number, number] }[] }[];
}
export interface Assessment {
  version?: number;
  limitations?: string;
  contributions?: Record<string, number>;
  exchange?: DetectorReport;
  vision?: DetectorReport;
  perception?: DetectorReport;
  objects?: DetectorReport;
  people?: PeopleReport;
  speech?: DetectorReport;
}
export interface TeamMember {
  id: string;
  name: string;
  role: Role;
}
export interface PublicConfig {
  demo: boolean;
  test_uploads: boolean;
  clear_review: boolean;
}
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
}
export interface Case {
  id: string;
  staged_reference_available?: boolean;
  review_original_id?: string;
  title: string;
  description: string;
  location: string;
  category: string;
  created_at: string;
  captured_at?: string;
  updated_at: string;
  synthetic: boolean;
  test_recording?: boolean;
  status: string;
  processing_status: string;
  processing_error?: string;
  privacy_status: string;
  risk_label: string;
  risk_score: number | null;
  assigned_to?: string;
  assigned_name?: string;
  version: number;
  duration?: number;
  owner_id: string;
  legal_hold: boolean;
  assessment: Assessment;
  stages: Stage[];
  evidence?: Evidence[];
  segments?: Segment[];
  events?: CaseEvent[];
  notes?: Note[];
  reviews?: Review[];
  audit?: AuditEntry[];
  summary?: Summary;
  can_retry?: boolean;
  related?: { id: string; title: string; status: string; processing_status: string; relation: string }[];
}
export const roleNames: Record<Role, string> = {
  citizen: 'Citizen',
  officer: 'Police officer',
  supervisor: 'Supervisor / Internal affairs',
  responder: 'Control room',
  admin: 'System administrator',
};
export const risks = ['Normal', 'Low Risk', 'Ambiguous', 'High Risk', 'Emergency', 'Unassessed'];
export const statusLabel = (value: string) => value.replaceAll('_', ' ').replace(/^./, (s) => s.toUpperCase());
export function evidenceScore(
  value: number | null | undefined,
  kind: string,
  source?: string | null,
  confidenceType?: string | null,
) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Score unavailable';
  let label = 'Model score';
  if (source === 'synthetic') label = 'Simulated score';
  else if (kind === 'visual_exchange') {
    if (source?.includes('learned-visual-transfer') || confidenceType?.includes('learned'))
      label = 'Learned exchange score';
    else if (source?.includes('visual-transfer-rules') || confidenceType?.includes('heuristic'))
      label = 'Heuristic support';
    else label = 'Exchange score';
  }
  return `${label} ${value.toFixed(3)} · uncalibrated`;
}
export const timecode = (seconds = 0) =>
  `${Math.floor(seconds / 60)
    .toString()
    .padStart(2, '0')}:${Math.floor(seconds % 60)
    .toString()
    .padStart(2, '0')}`;
const pakistanTime = new Intl.DateTimeFormat('en-PK', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'Asia/Karachi',
});
export const dateTime = (value: string) => pakistanTime.format(new Date(value));
/** Calendar day in Pakistan, as YYYY-MM-DD. The server groups cases by the same day. */
export const pakistanDay = (value: Date) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Karachi', dateStyle: 'short' }).format(value);
