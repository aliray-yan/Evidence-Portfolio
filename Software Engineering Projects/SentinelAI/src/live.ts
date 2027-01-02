import { api, post } from './api';

export type LiveSession = {
  id: string;
  owner_id: string;
  title: string;
  created_at: string;
  status: string;
  stop_reason: string;
  test_recording: boolean;
  preserved_cases?: { id: string; title: string; processing_status: string }[];
};
export type Finding = {
  epoch?: string;
  arrivalTiming?: string;
  id: string;
  seq: number;
  kind: string;
  created_at: string;
  category: string;
  snapshot_jpeg?: string;
  snapshot_rtp?: number;
  snapshot_width?: number;
  snapshot_height?: number;
  flagged: boolean;
  camera_moving?: boolean;
  start_rtp: number;
  end_rtp: number;
  start_seconds?: number;
  end_seconds?: number;
  confidence?: number;
  confidence_type?: string;
  detail: string;
  inference_seconds: number;
  result_latency_seconds: number;
  case_id?: string;
  boxes?: { rtp: number; xyxy: [number, number, number, number]; label: string }[];
  segments?: { id: string; start_rtp: number; end_rtp: number; text: string; uncertain: boolean }[];
  events?: { title: string; detail: string; references: string[] }[];
};
/** Counters the server reports while a camera is connected. Absent until analysis starts. */
export type StreamAnalysis = {
  epoch?: string;
  status?: string;
  detail?: string;
  vision?: string;
  exchange?: string;
  vision_error?: string;
  exchange_error?: string;
  video_windows?: number;
  skipped_video_windows?: number;
  vision_latency_p95_seconds?: number;
  last_video_seconds?: number;
  /** Quarter turns to the left that put the camera picture upright. */
  picture_turn?: number;
  exchange_method?: string;
  exchange_sample_hz?: number;
  exchange_frames?: number;
  skipped_exchange_frames?: number;
  expired_exchange_frames?: number;
  exchange_unsampled_slots?: number;
  exchange_max_queue_seconds?: number;
  exchange_latency_p95_seconds?: number | null;
  exchange_coverage?: {
    completed_windows?: number;
    scored_source_seconds?: number;
    gap_resets?: number;
    recent_scored_intervals?: [number, number][];
  };
};
export type StreamStatus = { available: boolean; error: string; published: boolean; analysis: StreamAnalysis };
export function coverageTimeline(end: number, intervals: [number, number][]) {
  const start = Math.max(0, end - 60);
  const segments: { start: number; end: number; scored: boolean }[] = [];
  let cursor = start,
    scoredSeconds = 0;
  for (const [first, last] of intervals) {
    const left = Math.max(first, cursor),
      right = Math.min(last, end);
    if (right <= left) continue;
    if (left > cursor) segments.push({ start: cursor, end: left, scored: false });
    segments.push({ start: left, end: right, scored: true });
    scoredSeconds += right - left;
    cursor = right;
  }
  if (cursor < end) segments.push({ start: cursor, end, scored: false });
  return { start, end, segments, scoredSeconds };
}
export function findingLabel(f: Finding) {
  return f.kind === 'visual_exchange'
    ? 'Possible Handover – Pending Human Review'
    : f.kind === 'violence'
      ? f.flagged
        ? 'Possible physical conflict'
        : 'Below violence threshold'
      : 'Historical finding';
}
export const rtpDelta = (value: number, origin: number) => ((value - origin + 2147483648) >>> 0) - 2147483648;
export function timing(result: Pick<Finding, 'start_rtp' | 'end_rtp'>, rtp?: number) {
  if (rtp === undefined) return 'unknown';
  if (rtpDelta(rtp, result.end_rtp) > 0) return 'late';
  return rtpDelta(rtp, result.start_rtp) >= 0 ? 'aligned' : 'ahead';
}
export function boxesAt(results: Finding[], rtp?: number) {
  return rtp === undefined
    ? []
    : results
        .flatMap((r) => r.boxes || [])
        .filter(
          (b) =>
            b.rtp === rtp &&
            b.xyxy.length === 4 &&
            b.xyxy.every((v) => Number.isFinite(v) && v >= 0 && v <= 1) &&
            b.xyxy[2] > b.xyxy[0] &&
            b.xyxy[3] > b.xyxy[1],
        );
}

/** Where the picture sits inside its screen. A sideways one is laid out with width and height swapped, then turned. */
export function pictureArea(
  video: Pick<HTMLVideoElement, 'clientWidth' | 'clientHeight' | 'videoWidth' | 'videoHeight'>,
  turn = 0,
) {
  const { clientWidth: w, clientHeight: h, videoWidth, videoHeight } = video,
    scale = Math.min(w / (videoWidth || w), h / (videoHeight || h)),
    across = (w - videoWidth * scale) / 2,
    down = (h - videoHeight * scale) / 2;
  return turn % 2
    ? { left: down, top: across, width: videoHeight * scale, height: videoWidth * scale }
    : { left: across, top: down, width: videoWidth * scale, height: videoHeight * scale };
}

export async function gathered(pc: RTCPeerConnection) {
  if (pc.iceGatheringState === 'complete') return;
  await new Promise<void>((resolve, reject) => {
    const done = () => {
      clearTimeout(timer);
      pc.removeEventListener('icegatheringstatechange', change);
    };
    const change = () => {
      if (pc.iceGatheringState === 'complete') {
        done();
        resolve();
      }
    };
    const timer = window.setTimeout(() => {
      done();
      reject(new Error('Camera connection timed out. Check that both devices use the same Wi-Fi.'));
    }, 8000);
    pc.addEventListener('icegatheringstatechange', change);
  });
}

export class LiveConnection {
  pc = new RTCPeerConnection({ iceServers: [] });
  stream: MediaStream | null = null;
  key = '';
  closed = false;
  awake: WakeLockSentinel | null = null;
  timer: ReturnType<typeof setTimeout> | undefined;
  buffer = 2500;
  constructor(
    public id: string,
    public direction: 'publish' | 'view',
    private feedback: (state: string) => void,
  ) {}
  setBuffer(milliseconds: number) {
    this.buffer = Math.max(0, Math.min(4000, milliseconds));
    let supported = true;
    for (const receiver of this.pc.getReceivers()) {
      if ('jitterBufferTarget' in receiver)
        (receiver as RTCRtpReceiver & { jitterBufferTarget: number }).jitterBufferTarget = this.buffer;
      else supported = false;
    }
    return supported;
  }
  /** A sleeping screen hides the page and stops the camera. Older browsers have no wake lock. */
  private async keepScreenOn() {
    const lock = await navigator.wakeLock?.request('screen').catch(() => null);
    if (this.closed) await lock?.release();
    else this.awake = lock ?? null;
  }
  async start(video: HTMLVideoElement) {
    try {
      if (this.direction === 'publish') {
        this.stream = await navigator.mediaDevices.getUserMedia({
          video: {
            width: { ideal: 640, max: 1280 },
            height: { ideal: 360, max: 720 },
            frameRate: { ideal: 15, max: 30 },
            facingMode: { ideal: 'environment' },
          },
          audio: false,
        });
        if (this.closed) {
          this.stream.getTracks().forEach((t) => t.stop());
          return;
        }
        video.srcObject = this.stream;
        void this.keepScreenOn();
        this.stream.getTracks().forEach((track) => {
          this.pc.addTrack(track, this.stream!);
          track.onended = () => {
            this.feedback('Camera permission ended. Reconnect to resume.');
            void this.close();
          };
        });
      } else {
        this.pc.addTransceiver('video', { direction: 'recvonly' });
        const remote = new MediaStream();
        video.srcObject = remote;
        this.pc.ontrack = (event) => {
          remote.addTrack(event.track);
          this.setBuffer(this.buffer);
          void video.play().catch(() => this.feedback('Press play to start the live picture.'));
        };
      }
      const codecs = RTCRtpSender.getCapabilities('video')?.codecs.filter(
        (c) => c.mimeType.toLowerCase() === 'video/h264',
      );
      if (!codecs?.length)
        throw new Error('This browser cannot publish the required H.264 stream. Try current Chrome on Android.');
      this.pc
        .getTransceivers()
        .filter((t) => t.receiver.track.kind === 'video')
        .forEach((t) => t.setCodecPreferences(codecs));
      this.pc.onconnectionstatechange = () => {
        if (this.closed) return;
        if (this.pc.connectionState === 'connected') this.feedback('Connected');
        if (['failed', 'disconnected'].includes(this.pc.connectionState)) {
          this.feedback('Stream interrupted. Reconnect the camera or viewer.');
          void this.close();
        }
      };
      this.setBuffer(this.buffer);
      await this.pc.setLocalDescription(await this.pc.createOffer());
      await gathered(this.pc);
      if (this.closed) return;
      const response = await api<{ sdp: string; connection: string }>(`/live/${this.id}/transport/${this.direction}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/sdp' },
        body: this.pc.localDescription!.sdp,
        signal: AbortSignal.timeout(20000),
      });
      this.key = response.connection;
      if (this.closed) {
        await api(`/live/${this.id}/connections/${this.key}`, { method: 'DELETE' });
        return;
      }
      await this.pc.setRemoteDescription({
        type: 'answer',
        sdp: response.sdp,
      });
      video.playbackRate = 1;
      await video.play().catch(() => {});
      const heartbeat = async () => {
        if (this.closed) return;
        try {
          await post(`/live/${this.id}/connections/${this.key}/heartbeat`);
        } catch (e) {
          this.feedback((e as Error).message);
          await this.close();
          return;
        }
        this.timer = setTimeout(heartbeat, 3000);
      };
      void heartbeat();
    } catch (e) {
      await this.close();
      throw e;
    }
  }
  async close() {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    this.pc.close();
    void this.awake?.release().catch(() => {});
    this.stream?.getTracks().forEach((t) => t.stop());
    if (this.key) await api(`/live/${this.id}/connections/${this.key}`, { method: 'DELETE' }).catch(() => {});
  }
}
