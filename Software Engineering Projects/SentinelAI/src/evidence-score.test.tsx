import { expect, test } from 'vitest';
import { evidenceScore } from './types';

test('case, preserved and live exchange scores identify the method that produced them', () => {
  for (const source of ['learned-visual-transfer', 'preserved-learned-visual-transfer']) {
    expect(evidenceScore(0.812, 'visual_exchange', source)).toBe('Learned exchange score 0.812 · uncalibrated');
  }
  expect(evidenceScore(0.812, 'visual_exchange', undefined, 'uncalibrated learned window score')).toContain(
    'Learned exchange score',
  );
  expect(evidenceScore(0.9, 'visual_exchange', 'preserved-visual-transfer-rules-v1')).toContain('Heuristic support');
  expect(evidenceScore(0.9, 'visual_exchange', undefined, 'heuristic temporal support')).toContain('Heuristic support');
});

test('legacy, simulated and unavailable scores do not acquire invented provenance', () => {
  expect(evidenceScore(0, 'visual_exchange', null, null)).toBe('Exchange score 0.000 · uncalibrated');
  expect(evidenceScore(0.5, 'visual_exchange', 'synthetic')).toContain('Simulated score');
  expect(evidenceScore(0.2, 'violence')).toContain('Model score');
  expect(evidenceScore(null, 'visual_exchange')).toBe('Score unavailable');
});
