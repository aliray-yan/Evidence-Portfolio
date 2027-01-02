import type { Sample } from './contract';

export interface Session {
  schema_version: string;
  session_id: string;
  vehicle_id: string;
  track_id: string;
  producer_version: string;
  physics_model_version: string;
  state: 'created' | 'running' | 'completed';
  created_at: string;
  count: number;
  missing_samples: number;
  duplicate_samples: number;
  rejected_batches: number;
  last_received_at: string | null;
  latest: Sample | null;
}
export interface Config { schema_version: string; pairing_required: boolean; lan_enabled: boolean; ai_enabled: boolean }
export interface Health { status: string; active_streams: number; storage_failures: number; rejected_batches: number }

export async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal, cache: 'no-store' });
  if (!response.ok) throw new Error(`Service returned ${response.status}. Check the local server.`);
  return response.json() as Promise<T>;
}
