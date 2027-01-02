import { test, expect, type Browser } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';

const camera = path.resolve('.local/several-cameras-test.y4m');
test.beforeAll(() => {
  fs.mkdirSync(path.dirname(camera), { recursive: true });
  execFileSync('python', [
    '-c',
    "import sys; from backend.pipeline import run_ffmpeg; run_ffmpeg(['-f','lavfi','-i','testsrc2=size=640x360:rate=15','-t','5','-pix_fmt','yuv420p',sys.argv[1]])",
    camera,
  ]);
});
test.use({
  launchOptions: {
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
    args: [
      '--use-fake-device-for-media-stream',
      '--use-file-for-fake-video-capture=' + camera,
      '--use-fake-ui-for-media-stream',
    ],
  },
});

async function phone(browser: Browser, title: string) {
  const page = await (
    await browser.newContext({ viewport: { width: 390, height: 844 }, permissions: ['camera'] })
  ).newPage();
  await page.goto('/');
  await page.getByLabel('Workspace role').selectOption('demo-citizen');
  await page.getByRole('button', { name: 'Enter demonstration' }).click();
  await expect(page.getByRole('heading', { name: 'Operations overview' })).toBeVisible();
  await page.goto('/live');
  await page.getByLabel('Session title').fill(title);
  await page.getByRole('checkbox', { name: /I have informed consent/ }).check();
  await page.getByRole('button', { name: 'Create camera session' }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await page.getByRole('button', { name: 'Start camera' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Connected' })).toBeVisible({ timeout: 25000 });
  return page;
}

test('two phones on one account stream together and a reviewer watches both', async ({ page, browser }) => {
  test.setTimeout(150000);
  const door = await phone(browser, 'Front door camera'),
    desk = await phone(browser, 'Service desk camera');
  await page.goto('/');
  await page.getByRole('button', { name: 'Enter demonstration' }).click();
  await expect(page.getByRole('link', { name: 'Live cameras', exact: true })).toBeVisible();
  await page.goto('/live');
  const frames = (name: string) =>
    page
      .getByLabel('Live picture from ' + name)
      .evaluate((v: HTMLVideoElement) => v.getVideoPlaybackQuality().totalVideoFrames);
  for (const name of ['Front door camera', 'Service desk camera'])
    await expect.poll(() => frames(name), { timeout: 30000 }).toBeGreaterThan(20);

  // An alert belongs to one camera only.
  await page.route('**/api/live/*/results?after=0', async (route) => {
    const id = route.request().url().split('/').at(-2);
    const { title } = await (await page.request.get('/api/live/' + id)).json();
    const alert = {
      id: 'synthetic-wall-ui',
      seq: 1,
      kind: 'visual_exchange',
      flagged: true,
      start_seconds: 12,
      end_seconds: 14,
      detail: 'Synthetic UI fixture, not a model finding.',
    };
    await route.fulfill({ json: { items: title === 'Service desk camera' ? [alert] : [] } });
  });
  await page.reload();
  const tile = (name: string) => page.getByRole('listitem').filter({ hasText: name });
  await expect(tile('Service desk camera')).toContainText('Possible Handover – Pending Human Review');
  await expect(tile('Front door camera')).toContainText('No alerts so far');
  await expect.poll(() => frames('Front door camera'), { timeout: 30000 }).toBeGreaterThan(20);
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(audit.violations).toEqual([]);
  fs.mkdirSync('.local/several-cameras', { recursive: true });
  await page.screenshot({ path: '.local/several-cameras/desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: '.local/several-cameras/phone.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.setViewportSize({ width: 1440, height: 1000 });

  // Stopping one camera leaves the other running.
  await door.getByRole('button', { name: 'End session', exact: true }).click();
  await door.getByRole('dialog').getByRole('button', { name: 'End session' }).click();
  await expect(tile('Front door camera').getByRole('heading')).toHaveCount(0, { timeout: 15000 });
  const before = await frames('Service desk camera');
  await expect.poll(() => frames('Service desk camera'), { timeout: 15000 }).toBeGreaterThan(before + 20);
  await tile('Service desk camera').getByRole('link', { name: 'Service desk camera' }).click();
  await expect(page.getByRole('heading', { name: 'Service desk camera' })).toBeVisible();
  await desk.context().close();
  await door.context().close();
});
