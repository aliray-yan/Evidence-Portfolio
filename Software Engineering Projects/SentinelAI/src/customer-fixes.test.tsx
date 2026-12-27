import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';
import { ApiError, api } from './api';
import { ReasonDialog, Unavailable, useResource } from './components';
import Capture from './pages/Capture';
import { Cases, Dashboard } from './pages/Overview';
import { pakistanDay } from './types';
import { uploadEvidence } from './upload';

const session = vi.hoisted(() => ({ role: 'citizen' }));
vi.mock('./main', () => ({ useApp: () => ({ user: { id: 'u1', role: session.role }, notify: vi.fn() }) }));
vi.mock('./api', async (original) => ({ ...(await original<typeof import('./api')>()), api: vi.fn(), post: vi.fn() }));
vi.mock('./upload', () => ({ uploadEvidence: vi.fn() }));

beforeEach(() => {
  URL.createObjectURL = () => 'blob:clip';
  URL.revokeObjectURL = () => {};
  vi.mocked(api).mockReset();
  vi.mocked(uploadEvidence).mockReset();
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
});

async function openCapture() {
  vi.mocked(api).mockResolvedValue({ demo: true, test_uploads: false, clear_review: true });
  const view = render(
    <MemoryRouter>
      <Capture />
    </MemoryRouter>,
  );
  await screen.findByText(/I authorize supervisors/);
  const input = view.container.querySelector<HTMLInputElement>('input[type="file"]')!;
  fireEvent.change(input, { target: { files: [new File(['x'.repeat(64)], 'clip.mp4', { type: 'video/mp4' })] } });
  fireEvent.click(screen.getByRole('checkbox', { name: /informed consent/ }));
  fireEvent.change(screen.getByLabelText('Case title'), { target: { value: 'A neutral title' } });
  return view;
}

test('a file the server can never accept unlocks the form instead of offering Resume', async () => {
  await openCapture();
  vi.mocked(uploadEvidence).mockRejectedValueOnce(new ApiError(415, 'File contents do not match a supported video.'));
  fireEvent.click(screen.getByRole('button', { name: 'Submit evidence' }));
  expect(await screen.findByText(/choose a different video/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Resume upload' })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Case title')).toBeEnabled();
});

test('a lost connection still offers Resume with the same details', async () => {
  await openCapture();
  vi.mocked(uploadEvidence).mockRejectedValueOnce(new ApiError(0, 'Connection lost.'));
  fireEvent.click(screen.getByRole('button', { name: 'Submit evidence' }));
  expect(await screen.findByRole('button', { name: 'Resume upload' })).toBeEnabled();
  expect(screen.getByLabelText('Case title')).toBeDisabled();
});

test('the privacy notice follows the clear-review choice', async () => {
  await openCapture();
  const choice = screen.getByRole('checkbox', { name: /I authorize supervisors/ });
  expect(choice).toBeChecked();
  expect(screen.getByText(/can play the clear original/)).toBeVisible();
  fireEvent.click(choice);
  expect(screen.getByText(/original is removed after successful processing/)).toBeVisible();
});

test('only roles that can open the alert center are sent there', async () => {
  const counts = { total: 1, awaiting_review: 1, active_alerts: 1, failed: 0, incomplete: 0, processing_samples: 0 };
  vi.mocked(api).mockResolvedValue({ ...counts, distribution: {}, trend: [], recent: [], alerts: [{ id: 'a' }] });
  const dashboard = () =>
    render(
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>,
    );
  const citizen = dashboard();
  expect(await screen.findByRole('link', { name: 'Open cases' })).toHaveAttribute('href', '/cases');
  expect(screen.queryByRole('link', { name: 'Open alert center' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Awaiting review/ })).toHaveAttribute('href', '/cases?status=needs_review');
  citizen.unmount();
  session.role = 'supervisor';
  dashboard();
  expect(await screen.findByRole('link', { name: 'Open alert center' })).toHaveAttribute('href', '/alerts');
});

test('the reason dialog requires ten real characters and reports failures', async () => {
  const save = vi.fn();
  const props = {
    open: true,
    title: 'Place a hold?',
    label: 'Place hold',
    busy: false,
    onClose: vi.fn(),
    onConfirm: save,
  };
  render(
    <ReasonDialog {...props} error="Server said no">
      Explanation
    </ReasonDialog>,
  );
  const button = screen.getByRole('button', { name: 'Place hold' });
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '            ' } });
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByRole('textbox'), { target: { value: ' Court request 42 ' } });
  fireEvent.click(button);
  expect(save).toHaveBeenCalledWith('Court request 42');
  expect(screen.getByText('Server said no')).toBeVisible();
});

test('a resource without a path makes no request', async () => {
  function Probe() {
    const { data, loading } = useResource<string>(null);
    return <p>{loading ? 'loading' : `idle ${data}`}</p>;
  }
  render(<Probe />);
  await act(async () => {});
  await waitFor(() => expect(screen.getByText('idle null')).toBeVisible());
  expect(api).not.toHaveBeenCalled();
});

test('days follow the Pakistan calendar after midnight there', () => {
  expect(pakistanDay(new Date('2026-12-21T18:59:00Z'))).toBe('2026-12-21');
  expect(pakistanDay(new Date('2026-12-21T19:00:00Z'))).toBe('2026-12-22');
});

test('an empty queue is not blamed on filters nobody set', async () => {
  vi.mocked(api).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 10 });
  const queue = (address: string) =>
    render(
      <MemoryRouter initialEntries={[address]}>
        <Cases />
      </MemoryRouter>,
    );
  const empty = queue('/cases');
  expect(await screen.findByText('No cases yet')).toBeVisible();
  empty.unmount();
  queue('/cases?q=nothing');
  expect(await screen.findByText('No cases match these filters')).toBeVisible();
});

test('an unavailable page has a heading, the reason and a way back', () => {
  render(
    <MemoryRouter>
      <Unavailable title="Case unavailable" message="Case not found." back="/cases" backLabel="Back to case queue" />
    </MemoryRouter>,
  );
  expect(screen.getByRole('heading', { level: 1, name: 'Case unavailable' })).toBeVisible();
  expect(screen.getByText('Case not found.')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Back to case queue' })).toHaveAttribute('href', '/cases');
});
