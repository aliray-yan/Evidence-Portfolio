import { test, expect, Page } from '@playwright/test';

const focused = (page: Page) =>
  page.evaluate(() => {
    const e = document.activeElement as HTMLElement;
    const s = getComputedStyle(e),
      r = e.getBoundingClientRect();
    return {
      tag: e.tagName,
      text: (e.getAttribute('aria-label') || (e as HTMLInputElement).labels?.[0]?.innerText || e.innerText || '')
        .trim()
        .slice(0, 60),
      visible: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2,
      inView: r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth && r.width > 0,
    };
  });
async function tabTo(page: Page, name: RegExp, limit = 90, key = 'Tab') {
  for (let i = 0; i < limit; i++) {
    await page.keyboard.press(key);
    if (name.test((await focused(page)).text)) return i + 1;
  }
  throw new Error(`${name} was not reached with ${limit} presses`);
}
const time = (page: Page) => page.getByLabel('Case evidence video').evaluate((v: HTMLVideoElement) => v.currentTime);

test('a reviewer completes a case using only the keyboard', async ({ page }) => {
  test.setTimeout(120000);
  await page.goto('/');
  await expect(page.getByLabel('Workspace role')).toHaveValue('demo-supervisor');
  await tabTo(page, /Enter demonstration/);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Operations overview' })).toBeVisible();
  await expect(page).toHaveTitle('Operations overview | SentinelAI');
  await page.keyboard.press('Shift+Tab'); // Navigation places focus on the page content.
  await tabTo(page, /^Case queue$/, 40, 'Shift+Tab');
  await page.keyboard.press('Enter');
  await expect(page).toHaveTitle(/Case queue/);
  await tabTo(page, /^Unofficial payment concern$/);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Unofficial payment concern', exact: true })).toBeVisible();
  await expect(page).toHaveTitle(/^Case SA-26-\d+ \| SentinelAI$/);
  await page
    .getByLabel('Case evidence video')
    .evaluate(
      (v: HTMLVideoElement) =>
        new Promise<void>((r) =>
          v.readyState >= 1 ? r() : v.addEventListener('loadedmetadata', () => r(), { once: true }),
        ),
    );

  // Every stop has a visible indicator, a name, and is on screen. Focus leaves the page without a trap.
  await page.locator('#main-content').focus();
  const stops: any[] = [];
  for (let i = 0; i < 90; i++) {
    await page.keyboard.press('Tab');
    const f = await focused(page);
    if (f.tag === 'BODY') break;
    stops.push(f);
  }
  expect(stops.length).toBeGreaterThan(10);
  expect(stops.length).toBeLessThan(90);
  expect(stops.filter((s) => s.tag !== 'VIDEO' && (!s.visible || !s.inView || !s.text))).toEqual([]);

  // Jump to an event from the timeline and hear where the video went.
  await page.locator('#main-content').focus();
  await tabTo(page, /^(Historical transcript|Event timeline)/);
  const tab = page.getByRole('tab', { name: /Event timeline/ });
  if ((await tab.getAttribute('aria-selected')) !== 'true') await page.keyboard.press('ArrowRight');
  await expect(tab).toBeFocused();
  await tabTo(page, /Go to 00:\d\d.*Simulated handover gesture/, 10);
  const label = (await focused(page)).text,
    seconds = Number(label.match(/00:(\d\d)/)![1]);
  await page.keyboard.press('Enter');
  await expect.poll(() => time(page)).toBeCloseTo(seconds, 0);
  await expect(
    page.getByRole('status').filter({ hasText: `Video moved to 00:${String(seconds).padStart(2, '0')}` }),
  ).toHaveCount(1);

  // Saving a note keeps the video position, the open tab and the place on the page.
  await page.getByLabel('Add a note').focus();
  await page.keyboard.type('Keyboard check: the movement at this time needs context.');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Keyboard check: the movement at this time needs context.')).toBeVisible();
  expect(await time(page)).toBeCloseTo(seconds, 0);
  expect((await focused(page)).tag).not.toBe('BODY');
  await expect(tab).toHaveAttribute('aria-selected', 'true');

  // The confirmation can be cancelled with Escape and returns focus to the button that opened it.
  await page.getByRole('combobox', { name: 'Review action', exact: true }).focus();
  await page.keyboard.type('Request');
  await expect(page.getByRole('combobox', { name: 'Review action', exact: true })).toHaveValue('request_evidence');
  await page.keyboard.press('Tab');
  await page.keyboard.type('Please supply the moments before this movement.');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Record this review action?' });
  await expect(dialog).toBeVisible();
  expect(await page.evaluate(() => !!document.activeElement?.closest('dialog'))).toBe(true);
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole('button', { name: 'Review & submit' })).toBeFocused();
  await page.keyboard.press('Enter');
  await tabTo(page, /Save to case history/, 6);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('status').filter({ hasText: 'Decision saved to the case history.' })).toHaveCount(1);
  await expect(dialog).not.toBeVisible();
  expect((await focused(page)).tag).not.toBe('BODY');
  expect(await time(page)).toBeCloseTo(seconds, 0);
});

test('the phone menu takes keyboard focus and closes with Escape', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Enter demonstration' }).click();
  await expect(page.getByRole('heading', { name: 'Operations overview' })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 800 });
  const toggle = page.getByRole('button', { name: 'Toggle navigation' });
  await toggle.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('link', { name: 'Overview', exact: true })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(toggle).toBeFocused();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await page.keyboard.press('Enter');
  await tabTo(page, /^Case queue$/, 5);
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Case queue', exact: true })).toBeVisible();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
});
