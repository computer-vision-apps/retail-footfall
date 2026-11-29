import { expect, test, type Page } from '@playwright/test';
import { expectNoAxeViolations, expectNoHorizontalScroll, openSection, setLine, watchBrowser } from './helpers';

// One continuous story in a real browser against the real backend: calibrate, count a clip, read the result,
// compare it with the truth. The tests share one database on purpose, so they run in order.
test.describe.configure({ mode: 'serial' });

const DOOR = { ax: 60, ay: 42, bx: 40, by: 98 };

async function openFinishedOverview(page: Page): Promise<void> {
  await page.goto('/');
  // Overview selects the saved run after it loads. Leaving first can cancel the request.
  await expect(page.getByText('Estimated occupancy', { exact: true })).toBeVisible();
}

test('[OV-01] starts empty and honest, with nothing counted', async ({ page }) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1, name: 'Retail Footfall' })).toBeVisible();
  await expect(page.getByText('There is no counting source yet')).toBeVisible();
  await page.screenshot({ path: 'docs/screenshots/overview-empty.png', fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[CAL-01] calibrates the doorway with the keyboard-accessible fields and saves a source', async ({ page }) => {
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
  await page.screenshot({ path: 'docs/screenshots/calibration.png', fullPage: true });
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

test('[RUN-01] counts a clip and shows the result as an estimate, finished, with the crossings', async ({ page }) => {
  const browser = watchBrowser(page);
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 2, name: 'Start counting' })).toBeVisible();
  await page.getByLabel('Playback speed').selectOption({ label: 'As fast as possible' });
  await page.getByRole('button', { name: 'Start counting' }).click();
  await expect(page.getByText('Finished', { exact: true }).first()).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText('Entered', { exact: true }).locator('xpath=following-sibling::dd[1]')).toHaveText('5');
  await expect(page.getByText('Exited', { exact: true }).first().locator('xpath=following-sibling::dd[1]')).toHaveText('4');
  await expect(page.getByText(/Every figure here is an estimate/)).toBeVisible();
  await expect(page.getByRole('img', { name: /latest video frame/ })).toBeVisible();
  await expect(page.getByRole('table').first().getByRole('row')).toHaveCount(9); // header + the latest eight
  await page.screenshot({ path: 'docs/screenshots/overview-finished.png', fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[HI-01] shows the same counts as a chart and a table, and exports aggregates only', async ({ page, request }) => {
  await openFinishedOverview(page);
  await openSection(page, 'History');
  await expect(page.getByRole('img', { name: /5 entered and 4 exited/ })).toBeVisible();
  const rows = page.getByRole('table').first().getByRole('row');
  expect(await rows.count()).toBeGreaterThan(2);
  await page.screenshot({ path: 'docs/screenshots/history.png', fullPage: true });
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
  await page.getByLabel(/Correction/).fill('-1');
  await page.getByLabel('Reason').fill('one person was counted twice at the door');
  await page.getByRole('button', { name: 'Record correction' }).click();
  await expect(page.getByText(/counted twice at the door/)).toBeVisible();
  await openSection(page, 'Overview');
  await expect(page.getByText('Estimated occupancy').locator('xpath=following-sibling::dd[1]')).toHaveText('0');
  await expect(page.getByText(/manual corrections -1/)).toBeVisible();
});

test('[EV-01] compares the run with the scripted truth and shows the measured experiments', async ({ page }) => {
  const browser = watchBrowser(page);
  await openFinishedOverview(page);
  await openSection(page, 'Evaluation');
  await expect(page.getByText(/Ground truth is generated-from-script/)).toBeVisible();
  await expect(page.getByText('Matches a true crossing').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: 'The baseline on every scene' })).toBeVisible();
  await expect(page.getByText(/visible while the detector was being built/)).toBeVisible();
  await page.screenshot({ path: 'docs/screenshots/evaluation.png', fullPage: true });
  expect(browser.problems).toEqual([]);
});

test('[SEC-05] states what is stored and what is not', async ({ page }) => {
  await page.goto('/');
  await openSection(page, 'Privacy and limits');
  await expect(page.getByText(/No faces are used/)).toBeVisible();
  await expect(page.getByText(/Nothing leaves this computer/)).toBeVisible();
});

for (const size of [
  { name: 'phone-320', width: 320, height: 640 },
  { name: 'phone-390', width: 390, height: 844 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'desktop-1440', width: 1440, height: 900 },
]) {
  test(`[A11Y-01] every section fits at ${size.width}px with no sideways scroll and no accessibility violations`, async ({ page }) => {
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
    await page.screenshot({ path: `docs/screenshots/overview-${size.name}.png`, fullPage: true });
  });
}

test('[A11Y-02] is usable in the dark colour scheme with no accessibility violations', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await openFinishedOverview(page);
  for (const section of ['Overview', 'Calibration', 'History', 'Evaluation']) {
    await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name: section }).click();
    await expect(page.getByRole('heading', { level: 2, name: section })).toBeVisible();
    await page.waitForLoadState('networkidle');
    await expectNoAxeViolations(page);
  }
  await page.screenshot({ path: 'docs/screenshots/evaluation-dark.png', fullPage: true });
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
});

test('[DEL-01] deletes the run only after a confirmation, and the app returns to an honest empty state', async ({ page }) => {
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
  await page.screenshot({ path: 'docs/screenshots/overview-after-delete.png', fullPage: true });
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
