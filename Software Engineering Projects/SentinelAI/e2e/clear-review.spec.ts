import { test, expect, Page, Browser } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

// Synthetic test pattern with a tone. The tone distinguishes the original from the silent privacy copy.
function clip(name: string, rate: number) {
  const file = path.resolve('test-results', name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  execFileSync('python', [
    '-c',
    'import sys,subprocess,imageio_ffmpeg as f;subprocess.run([f.get_ffmpeg_exe(),"-y","-loglevel","error",*sys.argv[1:]],check=True)',
    '-f',
    'lavfi',
    '-i',
    `testsrc2=size=320x240:rate=${rate}`,
    '-f',
    'lavfi',
    '-i',
    'sine=frequency=440',
    '-t',
    '4',
    '-c:v',
    'libx264',
    '-pix_fmt',
    'yuv420p',
    '-c:a',
    'aac',
    file,
  ]);
  return fs.readFileSync(file);
}
const digest = (b: Buffer) => createHash('sha256').update(b).digest('hex');

async function member(browser: Browser, role: string) {
  const page = await (await browser.newContext()).newPage();
  await page.goto('/');
  await page.getByLabel('Workspace role').selectOption('demo-' + role);
  await page.getByRole('button', { name: 'Enter demonstration' }).click();
  await expect(page.getByRole('heading', { name: 'Operations overview' })).toBeVisible();
  return page;
}

async function submit(page: Page, title: string, buffer: Buffer, clear: boolean) {
  await page.goto('/capture');
  const option = page.getByRole('checkbox', { name: /I authorize supervisors and administrators/ });
  await expect(option).toBeVisible();
  await option.setChecked(clear);
  await page.getByRole('checkbox', { name: /I have informed consent/ }).check();
  await page.getByLabel('Choose evidence video').setInputFiles({ name: 'clip.mp4', mimeType: 'video/mp4', buffer });
  await page.getByLabel('Case title').fill(title);
  await page.getByRole('button', { name: 'Submit evidence' }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
  await expect(page.getByText('Partial analysis.', { exact: true })).toBeVisible({ timeout: 60000 });
  return page.url().split('/').pop()!;
}

async function playing(page: Page) {
  const video = page.getByLabel('Case evidence video');
  await expect(video).toBeVisible();
  // Mean absolute difference between neighbouring pixels: low for a full-frame blur.
  return video.evaluate(async (v: HTMLVideoElement) => {
    v.muted = true;
    if (v.readyState < 2) await new Promise((r) => v.addEventListener('loadeddata', r, { once: true }));
    await v.play();
    const from = v.currentTime;
    const end = Date.now() + 8000;
    while (v.currentTime < from + 0.8 && Date.now() < end) await new Promise((r) => setTimeout(r, 50));
    v.pause();
    const c = document.createElement('canvas');
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    const g = c.getContext('2d')!;
    g.drawImage(v, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    let sum = 0,
      n = 0;
    for (let i = 0; i < d.length - 8; i += 4) {
      sum += Math.abs(d[i] - d[i + 4]);
      n++;
    }
    return {
      advanced: v.currentTime - from,
      detail: sum / n,
      src: new URL(v.currentSrc).pathname,
      error: v.error?.code ?? null,
    };
  });
}

test('clear originals follow submitter consent, reviewer role, access logging and policy', async ({ browser }) => {
  test.setTimeout(180000);
  const allowed = clip('clear-allowed.mp4', 12),
    refused = clip('clear-refused.mp4', 15);
  const citizen = await member(browser, 'citizen'),
    supervisor = await member(browser, 'supervisor'),
    admin = await member(browser, 'admin');
  const open = await submit(citizen, 'Clear review authorized fixture', allowed, true);
  const closed = await submit(citizen, 'Clear review declined fixture', refused, false);

  // The submitter receives only the blurred copy, even for their own recording.
  await citizen.goto('/cases/' + open);
  await expect(citizen.getByText('Silent privacy copy · full-frame blur')).toBeVisible();
  await expect(citizen.getByRole('button', { name: /Play (clear original|privacy-protected copy)/ })).toHaveCount(0);
  const blurredForOwner = await playing(citizen);
  expect(blurredForOwner.advanced).toBeGreaterThan(0.5);

  const record = await (await supervisor.request.get('/api/cases/' + open)).json(),
    original = '/api/evidence/' + record.review_original_id;
  expect(record.review_original_id).toBeTruthy();
  expect((await (await citizen.request.get('/api/cases/' + open)).json()).review_original_id).toBeUndefined();
  for (const role of ['citizen', 'officer', 'responder']) {
    const other = role === 'citizen' ? citizen : await member(browser, role);
    expect((await other.request.get(original)).status(), role).toBe(404);
    if (other !== citizen) await other.context().close();
  }

  for (const reviewer of [supervisor, admin]) {
    await reviewer.goto('/cases/' + open);
    await expect(reviewer.getByText('Original recording · reviewer access logged')).toBeVisible();
    await expect(reviewer.getByText('Authorized original')).toBeVisible();
    const clear = await playing(reviewer);
    expect(clear).toMatchObject({ src: original, error: null });
    expect(clear.advanced).toBeGreaterThan(0.5);
    // The served recording is byte-for-byte the submitted file.
    expect(digest(await (await reviewer.request.get(original)).body())).toBe(digest(allowed));
    const toggle = reviewer.getByRole('button', { name: 'Play privacy-protected copy' }),
      moment = () => reviewer.getByLabel('Case evidence video').evaluate((v: HTMLVideoElement) => v.currentTime);
    await reviewer.getByLabel('Case evidence video').evaluate((v: HTMLVideoElement) => {
      v.currentTime = 2.5;
    });
    await toggle.focus();
    await reviewer.keyboard.press('Enter');
    await expect(reviewer.getByText('Silent privacy copy · full-frame blur')).toBeVisible();
    await expect.poll(moment).toBeCloseTo(2.5, 1); // Same moment in the other copy.
    const blurred = await playing(reviewer);
    expect(blurred.src).not.toBe(original);
    expect(blurred.advanced).toBeGreaterThan(0.5);
    expect(clear.detail).toBeGreaterThan(blurred.detail * 2);
    await reviewer.getByRole('button', { name: 'Play clear original' }).press('Enter');
    await expect(reviewer.getByText('Original recording · reviewer access logged')).toBeVisible();
    expect(
      (await new AxeBuilder({ page: reviewer }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()).violations,
    ).toEqual([]);
  }
  const history = (await (await supervisor.request.get('/api/cases/' + open)).json()).audit;
  expect(
    new Set(history.filter((a: any) => a.action === 'evidence.original_view').map((a: any) => a.author)).size,
  ).toBe(2);

  // Declined authorization: no original is kept or offered.
  await supervisor.goto('/cases/' + closed);
  await expect(
    supervisor.getByText('A clear case video is unavailable under this recording’s consent or retention settings.'),
  ).toBeVisible();
  await expect(supervisor.getByRole('button', { name: /Play clear original/ })).toHaveCount(0);
  expect((await playing(supervisor)).advanced).toBeGreaterThan(0.5);

  // An administrator turning the policy off blocks playback at once, and restoring it returns access.
  const policy = async (allow: boolean) => {
    await admin.goto('/admin?tab=privacy');
    await admin.getByRole('checkbox', { name: /Allow encrypted clear originals/ }).setChecked(allow);
    await admin.getByLabel('Reason for change').fill('Browser check of clear original access.');
    await admin.getByRole('button', { name: 'Review policy changes' }).click();
    await admin.getByRole('button', { name: 'Save policy', exact: true }).click();
    await expect(admin.getByText('Policy saved. Historical assessments are unchanged.')).toBeVisible();
  };
  await supervisor.goto('/cases/' + open);
  await expect(supervisor.getByText('Authorized original')).toBeVisible();
  await policy(false);
  try {
    expect((await supervisor.request.get(original)).status()).toBe(404);
    await supervisor.reload();
    await expect(supervisor.getByText('Silent privacy copy · full-frame blur')).toBeVisible();
    await expect(supervisor.getByRole('button', { name: /Play clear original/ })).toHaveCount(0);
    await citizen.goto('/capture');
    await expect(citizen.getByRole('checkbox', { name: /I have informed consent/ })).toBeVisible();
    await citizen.waitForLoadState('networkidle');
    await expect(citizen.getByRole('checkbox', { name: /I authorize supervisors and administrators/ })).toHaveCount(0);
  } finally {
    await policy(true);
  }
  await supervisor.reload();
  expect((await playing(supervisor)).src).toBe(original);
  for (const page of [citizen, supervisor, admin]) await page.context().close();
});
