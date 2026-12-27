"""Compact measured stream report without snapshots, media or case identifiers."""
import argparse
import json
import math
from pathlib import Path
import statistics


def distribution(values):
    values = sorted(v for v in values if isinstance(v, (int, float)) and math.isfinite(v))
    if not values:
        return None
    return {'count': len(values), 'median': round(statistics.median(values), 4),
            'p95': round(values[math.ceil(.95 * len(values)) - 1], 4),
            'maximum': round(values[-1], 4)}


def summarize(source, output, note):
    if output.exists():
        raise ValueError('Preserve earlier summaries; choose a new output path')
    raw = json.loads(source.read_text(encoding='utf-8'))
    snapshots, results, frames = raw['snapshots'], raw['results'], raw['frames']
    if not snapshots:
        raise ValueError('No measured snapshots')
    final = snapshots[-1]
    report = {key: raw.get(key) for key in ('scope', 'started_at', 'completed', 'verification',
              'failure', 'requested_duration', 'elapsed', 'playback', 'playback_ratio',
              'source_rtp_samples', 'source_rtp_matches', 'exchange_rtp_samples', 'exchange_rtp_matches')}
    report.update(schema=1, raw_report=source.as_posix(), note=note,
                  quantiles='Nearest-rank p95; resource/status values are sampled, not every call',
                  final_counters={k: final.get(k) for k in ('decoded_frames', 'decode_errors',
                    'bridge_dropped', 'skipped_video_windows', 'skipped_exchange_frames', 'video_windows',
                    'exchange_frames', 'exchange_unsampled_slots', 'expired_exchange_frames', 'exchange_max_queue_seconds',
                    'exchange_coverage', 'exchange_queue_capacity', 'cpu_scheduling', 'vision_runtime', 'video_pending',
                    'exchange_pending', 'ring_bytes', 'recommended_buffer_ms',
                    'exchange_latency_p95_seconds', 'exchange_inference_p95_seconds')},
                  final_view=final['view'], all_sampled_playback_rates_one=all(s['view']['rate'] == 1 for s in snapshots))
    for kind in ('violence', 'visual_exchange'):
        selected = [r for r in results if r['kind'] == kind]
        report[kind] = {'results': len(selected), 'flagged': sum(bool(r.get('flagged')) for r in selected),
                       'inference_seconds': distribution([r.get('inference_seconds') for r in selected]),
                       'result_latency_seconds': distribution([r.get('result_latency_seconds') for r in selected]),
                       'sampling_error_seconds': distribution([r.get('sampling_error_seconds') for r in selected])}
    report['receiver_receive_to_callback_seconds'] = distribution(
        [(f['display'] - f['receive']) / 1000 for f in frames if f.get('receive') is not None])
    report['camera_capture_time_available'] = any(f.get('capture') is not None for f in frames)
    report['camera_capture_to_callback_seconds'] = distribution(
        [(f['display'] - f['capture']) / 1000 for f in frames if f.get('capture') is not None])
    report['resources'] = {key: distribution([s.get('resources', {}).get(key) for s in snapshots])
                           for key in ('backend_rss_mb', 'backend_cpu_percent', 'system_ram_percent', 'system_available_mb')}
    report['limits'] = ['One local browser camera with looped input. Physical Android and field accuracy require separate testing.',
                        'Exchange result latencies describe emitted positives only; status p95 includes recent samples.',
                        'Backend RSS excludes browser/MediaMTX; system RAM includes unrelated applications.',
                        'Missing samples/temporal resets reduce coverage; absence of a finding does not prove safety.',
                        'Source RTP matches do not measure spatial localization; active classifiers supply no boxes.']
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('completed', 'elapsed', 'playback_ratio', 'verification')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--note', default='')
    args = parser.parse_args()
    summarize(args.source, args.output, args.note)
