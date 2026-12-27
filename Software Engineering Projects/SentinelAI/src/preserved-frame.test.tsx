import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { api } from './api';
import { PreservedFrame } from './pages/PreservedFrame';

vi.mock('./api', () => ({ api: vi.fn() }));
afterEach(() => vi.mocked(api).mockReset());

test('opening a clear frame is explicit and uses the saved clip clock across RTP wrap', async () => {
  vi.mocked(api).mockResolvedValue({
    finding: { kind: 'visual_exchange', snapshot_jpeg: '/9j/AA==', snapshot_rtp: 45000 },
    replay: { start_rtp: 2 ** 32 - 45000, clock: 90000, duration: 2 },
  });
  render(<PreservedFrame evidenceId="saved" />);
  expect(api).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Inspect saved source frame' }));
  expect(await screen.findByAltText(/Original camera frame/)).toBeVisible();
  expect(screen.getByText(/00:01.000 in the saved clip/)).toBeVisible();
  expect(api).toHaveBeenCalledWith('/evidence/saved', expect.objectContaining({ cache: 'no-store' }));
  fireEvent.click(screen.getByRole('button', { name: 'Hide source frame' }));
  expect(screen.queryByRole('img')).toBeNull();
});

test('missing evidence gives an explanation without inventing a frame', async () => {
  vi.mocked(api).mockResolvedValue({ finding: { kind: 'visual_exchange' } });
  render(<PreservedFrame evidenceId="missing" />);
  fireEvent.click(screen.getByRole('button', { name: 'Inspect saved source frame' }));
  expect(await screen.findByText('This finding has no saved JPEG frame.')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Retry source frame' }));
  await waitFor(() => expect(api).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole('img')).toBeNull();
});
