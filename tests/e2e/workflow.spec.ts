import { expect, test, type Page } from '@playwright/test';
import { expectNoAxeViolations, expectNoHorizontalScroll, openSection, setLine, watchBrowser } from './helpers';

// One continuous story in a real browser against the real backend: calibrate, count a clip, read the result,
// compare it with the truth. The tests share one database on purpose, so they run in order.
test.describe.configure({ mode: 'serial' });

const DOOR = { ax: 60, ay: 42, bx: 40, by: 98 };

test('[DEMO-01] a fresh visitor can count, review and export the demo with one action', async ({ page, browser: edge }) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  const demo = page.getByRole('button', { name: 'Try demo' });
  await demo.focus({ timeout: 5_000 });
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');
  await expect(page.getByText('Finished', { exact: true }).first()).toBeVisible({ timeout: 90_000 });
  for (const [label, value] of [['Entered', '5'], ['Exited', '4'], ['Estimated occupancy', '1']] as const) {
    await expect(page.getByText(label, { exact: true }).first().locator('xpath=following-sibling::dd[1]')).toHaveText(value);
  }
  const video = page.getByLabel(/The clip, with each tracked person/);
  await expect.poll(() => video.evaluate((v) => (v as HTMLVideoElement).videoWidth), { timeout: 45_000 }).toBeGreaterThan(0);
  const crossings = page.getByRole('table', { name: /9 counted crossings/ });
  await expect(crossings.getByRole('row')).toHaveCount(10);
  await expect(crossings.getByRole('cell', { name: 'Entered', exact: true })).toHaveCount(5);
  await expect(crossings.getByRole('cell', { name: 'Exited', exact: true })).toHaveCount(4);
  await crossings.getByRole('button', { name: 'Go to' }).first().click();
  await expect.poll(() => video.evaluate((v) => (v as HTMLVideoElement).currentTime)).toBeGreaterThan(0);
  const crossingTime = await video.evaluate((v) => (v as HTMLVideoElement).currentTime);
  await page.getByRole('button', { name: 'Play', exact: true }).press('Enter');
  await expect.poll(() => video.evaluate((v) => (v as HTMLVideoElement).currentTime)).toBeGreaterThan(crossingTime + 0.1);
  await page.getByRole('button', { name: 'Pause', exact: true }).press('Enter');
  await expect(page.getByText(/of 50\.00 s/)).toBeVisible();
  await openSection(page, 'History');
  const href = await page.getByRole('link', { name: 'Download counts as CSV' }).getAttribute('href');
  const csv = await (await page.request.get(href ?? '')).text();
  const rows = csv.trim().split('\n').slice(1).map((row) => row.split(',').slice(-3));
  const totals = [0, 1, 2].map((column) => rows.reduce((total, row) => total + Number(row[column]), 0));
  expect(totals).toEqual([5, 4, 1]);
  await page.reload();
  await openSection(page, 'History');
  await expect(page.getByRole('link', { name: 'Download counts as CSV' })).toHaveAttribute('href', href ?? '');
  if (process.env.FOOTFALL_MODE === 'demo') {
    const visitor = await edge.newContext();
    try {
      const another = await visitor.newPage();
      await another.goto(page.url());
      await expect(another.getByRole('button', { name: 'Try demo' })).toBeVisible();
      expect((await another.request.get(new URL(href ?? '', page.url()).href)).status()).toBe(404);
    } finally {
      await visitor.close();
    }
  }
  await openFinishedOverview(page);
  await expect(page.getByLabel('Run', { exact: true }).locator('option')).toHaveCount(1);
  expect(browser.problems).toEqual([]);
  await openSection(page, 'Calibration');
  await page.getByRole('button', { name: 'Delete this source' }).click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  await expect(page.getByText('This clip has no source yet')).toBeVisible();
});

test('[DEMO-02] on a phone the counts are on the first screen, after the demo and after a new count', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto('/');
  // Phones differ in font width; a wide font must not push the counts off the screen.
  await page.evaluate(() => { document.body.style.fontFamily = 'Verdana, "DejaVu Sans", sans-serif'; });
  await page.getByRole('button', { name: 'Try demo' }).click();
  const entered = page.getByText('Entered', { exact: true }).first();
  await expect(page.getByText('Finished', { exact: true }).first()).toBeVisible({ timeout: 90_000 });
  await expect(entered).toBeInViewport();
  await page.getByLabel('Playback speed').selectOption('0');
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByLabel('Run', { exact: true }).locator('option')).toHaveCount(2);
  await expect(entered).toBeInViewport();
  await expect(page.getByRole('button', { name: 'Delete this run' })).toBeVisible({ timeout: 90_000 });
  await expectNoHorizontalScroll(page);
  await openSection(page, 'Calibration');
  await page.getByRole('button', { name: 'Delete this source' }).click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  await expect(page.getByText('This clip has no source yet')).toBeVisible();
});

async function openFinishedOverview(page: Page): Promise<void> {
  await page.goto('/');
  // Overview selects the saved run after it loads. Leaving first can cancel the request.
  await expect(page.getByText('Estimated occupancy', { exact: true })).toBeVisible();
}

test('[OV-01] starts empty and honest, with nothing counted', async ({ page }, info) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1, name: 'Retail Footfall' })).toBeVisible();
  await expect(page.getByText('There is no counting source yet')).toBeVisible();
  await page.screenshot({ path: info.outputPath('overview-empty.png'), fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[CAL-01] calibrates the doorway with the keyboard-accessible fields and saves a source', async ({ page }, info) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await openSection(page, 'Calibration');
  await expect(page.getByText('This clip has no source yet')).toBeVisible();
  await setLine(page, DOOR);
  await page.getByLabel('Which side is inside the store').selectOption('left');
  await expect(page.getByText(/The line is valid/)).toBeVisible();
  await page.getByLabel('Name for this source').fill('Front door');
  await page.getByRole('button', { name: 'Save as a new source' }).click();
  await expect(page.getByText(/Saved as line version 1/)).toBeVisible();
  await page.screenshot({ path: info.outputPath('calibration.png'), fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[CAL-02] an end point can be moved with the arrow keys and the field follows', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Calibration');
  const fieldA = page.getByLabel('Point A across (%)');
  await expect(fieldA).toHaveValue('60');
  await page.getByRole('button', { name: /End point A/ }).focus();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Shift+ArrowRight');
  await expect(fieldA).toHaveValue('66');
});

test('[CAL-03] refuses an unusable line and says why', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Calibration');
  await setLine(page, { ax: 50, ay: 50, bx: 50, by: 50 });
  await expect(page.getByRole('alert')).toContainText('different places');
  await expect(page.getByRole('button', { name: /^Save/ })).toBeDisabled();
});

test('[RUN-01] counts a clip and shows the result as an estimate, finished, with the crossings', async ({ page }, info) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 2, name: 'Start counting' })).toBeVisible();
  // The sample clips are drawn figures: the person detector is trained on real people, so use the classical one.
  await expect(page.getByLabel('Detector')).toHaveValue('motion');
  await page.getByLabel('Playback speed').selectOption({ label: 'As fast as possible' });
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByText('Finished', { exact: true }).first()).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText('Entered', { exact: true }).locator('xpath=following-sibling::dd[1]')).toHaveText('5');
  await expect(page.getByText('Exited', { exact: true }).first().locator('xpath=following-sibling::dd[1]')).toHaveText('4');
  await expect(page.getByText(/Every figure here is an estimate/)).toBeVisible();
  await expect(page.getByLabel(/The clip, with each tracked person/)).toBeVisible();
  await expect(page.getByRole('table', { name: /9 counted crossings/ }).getByRole('row')).toHaveCount(10);
  await expect(page.getByRole('table', { name: /Latest 8 crossings/ }).getByRole('row')).toHaveCount(9);
  await page.screenshot({ path: info.outputPath('overview-finished.png'), fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[HI-01] shows the counts as a chart and a table, and exports aggregates only', async ({ page, request }, info) => {
  await openFinishedOverview(page);
  await openSection(page, 'History');
  await expect(page.getByRole('img', { name: /5 entered and 4 exited/ })).toBeVisible();
  const rows = page.getByRole('table').first().getByRole('row');
  expect(await rows.count()).toBeGreaterThan(2);
  await page.screenshot({ path: info.outputPath('history.png'), fullPage: true });
  const href = await page.getByRole('link', { name: 'Download counts as CSV' }).getAttribute('href');
  const csv = await request.get(href ?? '');
  expect(csv.headers()['content-disposition']).toContain('attachment');
  const text = await csv.text();
  expect(text.split('\n')[0]).toBe('source,bucket_start_utc,bucket_seconds,entered,exited,net');
  expect(text.toLowerCase()).not.toContain('track');
});

test('[HI-03] records a correction and the estimate follows it, kept as an auditable entry', async ({ page }) => {
  await openFinishedOverview(page);
  await openSection(page, 'History');
  await page.getByLabel(/Correction/).fill('-2');
  await page.getByLabel('Reason').fill('one person was counted twice at the door');
  await page.getByRole('button', { name: 'Record correction' }).click();
  await expect(page.getByText(/counted twice at the door/)).toBeVisible();
  await openSection(page, 'Overview');
  await expect(page.getByText('Estimated occupancy').locator('xpath=following-sibling::dd[1]')).toHaveText('-1');
  await expect(page.getByText(/manual corrections -2/)).toBeVisible();
  await expect(page.getByText('Entered', { exact: true }).first().locator('xpath=following-sibling::dd[1]')).toHaveText('5');
  await expect(page.getByText('Exited', { exact: true }).first().locator('xpath=following-sibling::dd[1]')).toHaveText('4');
  await page.getByRole('button', { name: 'Review corrections' }).click();
  await expect(page.getByRole('heading', { name: 'History', exact: true })).toBeFocused();
});

test('[EV-01] compares the run with the scripted truth and shows the measured experiments', async ({ page }, info) => {
  const browser = watchBrowser(page);
  await openFinishedOverview(page);
  await openSection(page, 'Evaluation');
  await expect(page.getByText(/Ground truth is generated-from-script/)).toBeVisible();
  await expect(page.getByText('Matches a true crossing').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: 'The baseline on every scene' })).toBeVisible();
  await expect(page.getByText(/seen while it was built/)).toBeVisible();
  await expect(page.getByRole('heading', { name: /Accuracy on real footage/ })).toBeVisible();
  const doorway = page.getByRole('region', { name: 'Doorway footage' });
  await expect(doorway.getByText(/Treat these rows as provisional/)).toBeVisible();
  await expect(page.getByText('Author draft', { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: info.outputPath('evaluation.png'), fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[SEC-05] states what is stored and what is not', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Privacy and limits');
  await expect(page.getByText(/No faces are used/)).toBeVisible();
  await expect(page.getByText(/The app sends nothing over the network/)).toBeVisible();
});

for (const size of [
  { name: 'phone-320', width: 320, height: 640 },
  { name: 'phone-390', width: 390, height: 844 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'desktop-1440', width: 1440, height: 900 },
]) {
  test(`[A11Y-01] every section fits at ${size.width}px with no sideways scroll and no accessibility violations`, async ({ page }, info) => {
    await page.setViewportSize({ width: size.width, height: size.height });
    await openFinishedOverview(page);
    for (const section of ['Overview', 'Calibration', 'History', 'Evaluation', 'Privacy and limits']) {
      await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: section }).click();
      await expect(page.getByRole('heading', { level: 2, name: section })).toBeVisible();
      await page.waitForLoadState('networkidle');
      await expectNoHorizontalScroll(page);
      await expectNoAxeViolations(page);
    }
    await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: 'Overview' }).click();
    await page.screenshot({ path: info.outputPath(`overview-${size.name}.png`), fullPage: true });
  });
}

test('[A11Y-02] is usable in the dark colour scheme with no accessibility violations', async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await openFinishedOverview(page);
  for (const section of ['Overview', 'Calibration', 'History', 'Evaluation']) {
    await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: section }).click();
    await expect(page.getByRole('heading', { level: 2, name: section })).toBeVisible();
    await page.waitForLoadState('networkidle');
    await expectNoAxeViolations(page);
  }
  await page.screenshot({ path: info.outputPath('evaluation-dark.png'), fullPage: true });
});

test('[A11Y-03] stays readable at 200 percent text size', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await openFinishedOverview(page);
  // The CSP forbids injecting a <style> element (and blocked the first attempt at this test), so set it through the CSSOM.
  await page.evaluate(() => document.documentElement.style.setProperty('font-size', '200%', 'important'));
  for (const section of ['Overview', 'Calibration', 'History']) {
    await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: section }).click();
    await expect(page.getByRole('heading', { level: 2, name: section })).toBeVisible();
    await expectNoHorizontalScroll(page);
  }
  await page.evaluate(() => {
    document.documentElement.style.removeProperty('font-size');
    document.documentElement.style.zoom = '2';
  });
  await openSection(page, 'Overview');
  await expect(page.getByText('Estimated occupancy', { exact: true })).toBeVisible();
  await expectNoHorizontalScroll(page);
});

test('[DEL-01] deletes the run only after a confirmation, and the app returns to an honest empty state', async ({ page }, info) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Delete this run' }).click();
  await expect(page.getByText(/counts permanently/)).toBeVisible();
  await page.getByRole('button', { name: 'Keep it' }).click();
  await expect(page.getByText('Entered', { exact: true }).first()).toBeVisible(); // nothing was deleted by asking
  await page.getByRole('button', { name: 'Delete this run' }).click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Counts so far' })).toHaveCount(0);
  await expect(page.getByRole('heading', { level: 2, name: 'Overview' })).toBeFocused();
  await expect(page.getByLabel('Run', { exact: true })).toBeDisabled();
  await expect(page.getByRole('option', { name: 'No runs yet' })).toBeAttached();
  await page.screenshot({ path: info.outputPath('overview-after-delete.png'), fullPage: true });
});

test('[CAL-07] deletes the source only after a confirmation, then offers to calibrate a new one', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Calibration');
  await expect(page.getByText(/Editing the source Front door/)).toBeVisible();
  await page.getByRole('button', { name: 'Delete this source' }).click();
  await expect(page.getByText(/every run under it permanently/)).toBeVisible();
  await expectNoAxeViolations(page); // the question itself must be accessible, not only the page it interrupts
  await page.getByRole('button', { name: 'Keep it' }).click();
  await expect(page.getByText(/Editing the source Front door/)).toBeVisible(); // nothing was deleted by asking
  await page.getByRole('button', { name: 'Delete this source' }).click();
  await page.getByRole('button', { name: 'Delete permanently' }).click();
  await expect(page.getByText('This clip has no source yet')).toBeVisible();
  await expect(page.getByRole('heading', { level: 2, name: 'Calibration' })).toBeFocused();
});

test('[SEC-01] the API refuses a request from another origin and a foreign Host header', async ({ request }) => {
  const foreignOrigin = await request.post('/api/v1/sources', { headers: { Origin: 'http://evil.example' }, data: {} });
  expect(foreignOrigin.status()).toBe(403);
  const body = (await foreignOrigin.json()) as { error: { code: string } };
  expect(body.error.code).toBe('origin_not_allowed');
  const security = await request.get('/api/v1/catalog');
  expect(security.headers()['content-security-policy']).toContain("frame-ancestors 'none'");
});

test('[UP-01] uploads your own video, counts it and plays it back with the overlay', async ({ page }, info) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await openSection(page, 'Calibration');
  await page.getByLabel('Video file').setInputFiles('samples/clear_single.mp4');
  await expect(page.getByLabel('Name shown in the clip list')).toHaveValue('clear_single');
  await page.getByLabel('Name shown in the clip list').fill('My own door');
  await page.getByRole('button', { name: 'Upload video' }).click();
  await expect(page.getByLabel('Clip', { exact: true })).toHaveValue(/^upload_/, { timeout: 30_000 });
  await setLine(page, DOOR);
  await page.getByLabel('Which side is inside the store').selectOption('left');
  await page.getByLabel('Name for this source').fill('Uploaded door');
  await page.getByRole('button', { name: 'Save as a new source' }).click();
  await expect(page.getByText(/Saved as line version 1/)).toBeVisible();
  await openSection(page, 'Overview');
  await page.getByLabel('Detector').selectOption({ label: 'Classical baseline (background subtraction)' });
  await page.getByLabel('Playback speed').selectOption({ label: 'As fast as possible' });
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByText('Finished', { exact: true }).first()).toBeVisible({ timeout: 90_000 });
  const video = page.getByLabel(/The clip, with each tracked person/);
  await expect(video).toBeVisible();
  // The browser really decodes it (the sample is re-encoded to WebM for browsers if needed).
  await expect.poll(() => video.evaluate((v) => (v as HTMLVideoElement).duration), { timeout: 30_000 }).toBeGreaterThan(40);
  const counted = page.getByRole('table', { name: /counted crossing/ });
  await counted.getByRole('button', { name: 'Go to' }).first().click();
  await expect.poll(() => video.evaluate((v) => (v as HTMLVideoElement).currentTime)).toBeGreaterThan(0);
  await page.getByRole('button', { name: 'Forward one frame' }).click();
  await expectNoAxeViolations(page);
  await page.screenshot({ path: info.outputPath('overlay-playback.png'), fullPage: true });
  expect(browser.problems).toEqual([]);
});

for (const size of [
  { name: 'desktop', width: 1280, height: 800 },
  { name: 'phone-320', width: 320, height: 640 },
]) {
  test(`[REL-04] stopping a run keeps it listed as stopped, and a new run finishes, at ${size.width}px`, async ({ page }) => {
    const browser = watchBrowser(page);
    await page.setViewportSize({ width: size.width, height: size.height });
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 2, name: 'Start counting' })).toBeVisible();
    await page.getByLabel('Detector').selectOption({ label: 'Classical baseline (background subtraction)' });
    await page.getByLabel('Playback speed').selectOption({ label: '1 times real time' });
    await page.getByRole('button', { name: 'Start counting' }).click();
    await expect(page.getByRole('button', { name: 'Stop this run' })).toBeVisible({ timeout: 30_000 });
    await page.getByRole('button', { name: 'Stop this run' }).click();
    // The Run list names the status; the badge of a stopped run says "Finished" because its counts are final.
    const runs = page.getByLabel('Run', { exact: true });
    await expect(runs.locator('option:checked')).toContainText('Stopped', { timeout: 30_000 });
    await expect(page.getByText('Entered', { exact: true }).first()).toBeVisible(); // what was counted so far is kept
    await expectNoHorizontalScroll(page);
    await expectNoAxeViolations(page);
    // Recovery: start again from the same source and let it finish.
    await page.getByLabel('Playback speed').selectOption({ label: 'As fast as possible' });
    await page.getByRole('button', { name: 'Start counting' }).click();
    await expect(runs.locator('option:checked')).toContainText('Finished', { timeout: 90_000 });
    await expect(runs.locator('option', { hasText: 'Stopped' }).first()).toBeAttached(); // the stopped run stays listed
    await expect(page.getByText(/Time per frame/)).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectNoAxeViolations(page);
    expect(browser.problems).toEqual([]);
  });
}
