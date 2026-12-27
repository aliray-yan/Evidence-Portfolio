// Exercises the offline review in a fresh browser. All marks are temporary QA data.
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from '@playwright/test';

const reviewDir = path.resolve('.local/exchange-research/item-label-review');
const edge = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || (existsSync(edge) ? edge : undefined);
const browser = await chromium.launch({ executablePath });
const temp = await mkdtemp(path.join(tmpdir(), 'sentinel-review-qa-'));
try {
  const context = await browser.newContext({ acceptDownloads: true, offline: true });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(pathToFileURL(path.join(reviewDir, 'review.html')).href);
  await page.waitForFunction(() => typeof picture !== 'undefined' && picture?.complete);
  const zoom = page.getByRole('button', {name: 'Source size'});
  await zoom.click();
  assert.equal(await zoom.getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('canvas').evaluate(el => el.getBoundingClientRect().width), await page.locator('canvas').evaluate(el => el.width));
  await zoom.click();
  const manifest = JSON.parse(await readFile(path.join(reviewDir, 'manifest.json'), 'utf8'));
  assert.equal(manifest.clips.length, 22);
  assert.equal(await page.locator('#clip option').count(), manifest.clips.length);
  await page.getByRole('button', {name: 'Check window'}).click();
  assert.equal(await page.getByRole('status').innerText(), 'Choose a window outcome.');
  await page.getByLabel('Item and holder').selectOption('holder_A');
  for (const [label, value] of [['Left', 1], ['Top', 2], ['Right', 11], ['Bottom', 12]]) {
    await page.getByLabel(label, {exact: true}).fill(String(value));
  }
  await page.getByRole('button', {name: 'Apply box'}).click();
  await page.reload();
  await page.waitForFunction(() => picture?.complete);
  assert.equal(await page.getByLabel('Right', {exact: true}).inputValue(), '11');
  await page.getByLabel('Window outcome').selectOption('indeterminate');
  for (let i = 0; i < manifest.clips[0].frames.length; i++) {
    if (i) await page.getByRole('button', {name: 'Next frame'}).click();
    await page.getByLabel('Item and holder').selectOption('item_unseen');
  }
  await page.getByRole('button', {name: 'Check window'}).click();
  assert.equal(await page.getByRole('status').innerText(), 'Window complete.');
  assert.match(await page.locator('#progress').innerText(), /^1 of 22 /);
  const download = page.waitForEvent('download');
  await page.getByRole('button', {name: 'Export review'}).click();
  const saved = path.join(temp, 'partial.json');
  await (await download).saveAs(saved);
  const data = JSON.parse(await readFile(saved, 'utf8'));
  assert.equal(data.package, manifest.package);
  const marks = Object.values(data.reviews[manifest.clips[0].id].frames);
  assert.equal(marks.length, 8);
  assert.ok(marks.every(mark => mark.state === 'item_unseen' && mark.box === null));
  await page.getByLabel('Window', {exact: true}).selectOption({label: '2'});
  assert.equal(await page.getByLabel('Window', {exact: true}).inputValue(), '1');
  await page.getByRole('button', {name: 'Play sequence'}).click();
  await page.waitForFunction(() => document.querySelector('#frame').textContent.includes('Frame 8 of 8'));
  await page.waitForFunction(() => document.querySelector('#play').textContent === 'Play sequence');
  await page.getByRole('button', {name: 'Previous frame'}).click();
  await page.getByLabel('Window outcome').selectOption('transfer');
  await page.getByRole('button', {name: 'Check window'}).click();
  assert.match(await page.getByRole('status').innerText(), /Review frame/);
  page.once('dialog', dialog => dialog.accept());
  await page.getByLabel('Resume saved review').setInputFiles(saved);
  await page.waitForFunction(() => document.querySelector('#message').textContent === 'Saved review restored.');
  assert.equal(await page.getByLabel('Window outcome').inputValue(), '');
  await page.getByLabel('Resume saved review').setInputFiles({
    name: 'unrelated.json', mimeType: 'application/json', buffer: Buffer.from('{}')
  });
  await page.waitForFunction(() => document.querySelector('#message').textContent.includes('invalid'));
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Narrow viewport overflows');
  assert.deepEqual(errors, []);
  console.log('Offline review passed in Chromium. Checked source playback, box editing, persistence, validation, download, restore and narrow layout.');
} finally {
  await browser.close();
  await rm(temp, {recursive: true, force: true});
}
