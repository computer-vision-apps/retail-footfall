import { expect, test } from '@playwright/test';
import { configSchema } from '../../src/api/schemas';
import { expectNoHorizontalScroll, openSection } from './helpers';

const publicDemo = process.env.FOOTFALL_MODE === 'demo';
const uploadsAllowed = !publicDemo || process.env.FOOTFALL_DEMO_UPLOADS === '1';
const configUrl = '**/api/v1/config';
const clip = 'samples/clear_single.mp4';
const mediaWrite = /\/api\/v1\/(uploads|cameras)/;

test('recovers from the first config failure before offering media', async ({ page }) => {
  let reads = 0;
  const writes: string[] = [];
  page.on('request', (request) => {
    if (mediaWrite.test(request.url()) && request.method() === 'POST') writes.push(request.url());
  });
  await page.route(configUrl, (route) =>
    ++reads === 1 ? route.fulfill({ status: 503 }) : route.continue());

  const failed = page.waitForResponse((response) => response.url().endsWith('/config') && response.status() === 503);
  await page.goto('/');
  await failed;
  await page.setViewportSize({ width: 320, height: 800 });
  await openSection(page, 'Calibration');
  const file = page.locator('#upload-file');
  const publicWarning = page.getByRole('note').filter({ hasText: /Public demo/ });
  const retry = page.getByRole('button', { name: 'Retry server settings' });
  await expect(retry).toBeVisible();
  await expect(file).toHaveCount(0);
  await expect(page.locator('#camera-agree')).toHaveCount(0);
  await expect(page.getByLabel('Clip', { exact: true })).toBeVisible();
  expect(reads).toBe(1);
  expect(writes).toEqual([]);
  await expectNoHorizontalScroll(page);

  await retry.focus();
  await page.keyboard.press('Enter');
  if (publicDemo) await expect(publicWarning).toContainText(/do not upload private video/i);
  else await expect(page.getByText(/saved in this app's data folder/)).toBeVisible();
  await expect(page.locator('#camera-agree')).toHaveCount(publicDemo ? 0 : 1);
  if (!uploadsAllowed) {
    await expect(file).toHaveCount(0);
    expect(writes).toEqual([]);
    return;
  }

  const upload = page.getByRole('button', { name: /^Upload video$/ });
  await file.setInputFiles(clip);
  expect(writes).toEqual([]);
  const accepted = page.waitForResponse((response) => response.url().includes('/api/v1/uploads?') &&
    response.request().method() === 'POST');
  await upload.focus();
  await page.keyboard.press('Enter');
  expect((await accepted).status()).toBe(201);
  await expect(file).toHaveValue('');
  await expect(page.locator('#upload-name')).toHaveValue('');
  await expect(upload).toBeDisabled();
  expect(writes).toHaveLength(1);

  await file.setInputFiles(clip);
  await expect(upload).toBeEnabled();
  expect(writes).toHaveLength(1);
});

test('a malformed response and an expired snapshot both leave samples usable', async ({ page }) => {
  const writes: string[] = [];
  page.on('request', (request) => {
    if (mediaWrite.test(request.url()) && request.method() === 'POST') writes.push(request.url());
  });
  await page.route(configUrl, (route) => route.fulfill({ json: { mode: 'local', uploads: true } }), { times: 1 });
  await page.clock.install();
  await page.goto('/');
  await openSection(page, 'Calibration');
  const retry = page.getByRole('button', { name: 'Retry server settings' });
  await expect(retry).toBeVisible();
  await expect(page.locator('#upload-file, #camera-agree')).toHaveCount(0);
  await expect(page.getByLabel('Clip', { exact: true })).toBeVisible();
  await retry.click();
  const ready = publicDemo ? page.getByRole('note').filter({ hasText: /Public demo/ }) : page.locator('#upload-file');
  await expect(ready).toBeVisible();
  if (uploadsAllowed) await page.locator('#upload-file').setInputFiles(clip);
  await page.clock.fastForward(61_000);
  await expect(retry).toBeVisible();
  await expect(ready).toHaveCount(0);
  await expect(page.locator('#upload-file, #camera-agree')).toHaveCount(0);
  await retry.click();
  await expect(ready).toBeVisible();
  if (uploadsAllowed) await expect(page.locator('#upload-file')).toHaveValue('');
  expect(writes).toEqual([]);
});

test('a changed policy after file selection requires a fresh intentional upload', async ({ page }) => {
  test.skip(!publicDemo || !uploadsAllowed, 'Uses the real upload-enabled demo after a simulated mode change');
  const writes: string[] = [];
  page.on('request', (request) => {
    if (mediaWrite.test(request.url()) && request.method() === 'POST') writes.push(request.url());
  });
  await page.route(configUrl, async (route) => {
    const response = await route.fetch();
    const actual = configSchema.parse(await response.json());
    await route.fulfill({ response, json: { ...actual, mode: 'local', cameras: true, demoRetentionMinutes: null } });
  }, { times: 1 });
  await page.goto('/');
  await openSection(page, 'Calibration');
  const file = page.locator('#upload-file');
  const submit = page.getByRole('button', { name: /^Upload video$/ });
  await file.setInputFiles(clip);
  await submit.click();
  await expect(page.getByRole('note').filter({ hasText: /Public demo/ })).toBeVisible();
  await expect(page.locator('#camera-agree')).toHaveCount(0);
  await expect(file).toHaveValue('');
  await expect(submit).toBeDisabled();
  expect(writes).toEqual([]);
  await file.setInputFiles(clip);
  const accepted = page.waitForResponse((response) => response.url().includes('/api/v1/uploads?'));
  await submit.click();
  expect((await accepted).status()).toBe(201);
  expect(writes).toHaveLength(1);
});

test('leaving Calibration during verification sends no media and an expired response cannot restore access', async ({ page }) => {
  test.skip(!uploadsAllowed, 'Requires a selectable video');
  const writes: string[] = [];
  page.on('request', (request) => {
    if (mediaWrite.test(request.url()) && request.method() === 'POST') writes.push(request.url());
  });
  await page.clock.install();
  await page.goto('/');
  await openSection(page, 'Calibration');
  const file = page.locator('#upload-file');
  await file.setInputFiles(clip);
  let release = (): void => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route(configUrl, async (route) => {
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  }, { times: 1 });
  const read = page.waitForRequest(configUrl);
  await page.getByRole('button', { name: /^Upload video$/ }).click();
  await read;
  await openSection(page, 'Overview');
  await page.clock.fastForward(61_000);
  const retry = page.getByRole('button', { name: 'Retry server settings' });
  await expect(retry).toBeVisible();
  release();
  await openSection(page, 'Calibration');
  await expect(file).toHaveCount(0);
  expect(writes).toEqual([]);
  await retry.click();
  await expect(file).toHaveValue('');
});
