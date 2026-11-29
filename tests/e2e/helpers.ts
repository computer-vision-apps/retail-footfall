import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';

/** Collects everything the browser itself complains about, so a test can assert there was none. */
export function watchBrowser(page: Page): { problems: string[] } {
  const problems: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error' || message.type() === 'warning') problems.push(`console ${message.type()}: ${message.text()}`);
  });
  page.on('pageerror', (error) => problems.push(`page error: ${error.message}`));
  page.on('requestfailed', (request) => {
    const reason = request.failure()?.errorText ?? '';
    // The app cancels requests it no longer needs (a changed screen, a newer request) and closes the live event
    // stream when a run ends. The browser reports both as an abort. Anything else failing is a real problem.
    const ownApiRead = request.method() === 'GET' && new URL(request.url()).pathname.startsWith('/api/v1/');
    if (ownApiRead && reason === 'net::ERR_ABORTED') return;
    problems.push(`request failed: ${request.url()} ${reason}`);
  });
  page.on('response', (response) => {
    if (response.status() >= 400) problems.push(`HTTP ${response.status()}: ${response.url()}`);
  });
  return { problems };
}

export async function openSection(page: Page, name: string): Promise<void> {
  await page.getByRole('navigation', { name: 'Sections' }).getByRole('button', { name }).click();
  await expect(page.getByRole('heading', { level: 2, name })).toBeFocused();
}

export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, 'the page must not scroll sideways').toBeLessThanOrEqual(0);
}

/** WCAG 2.2 A and AA rules that a scanner can check. A clean scan is evidence, not proof of conformance. */
export async function expectNoAxeViolations(page: Page): Promise<void> {
  const scan = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  const summary = scan.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length} nodes) ${v.nodes[0]?.target.join(' ')}`);
  expect(summary).toEqual([]);
}

/** Set the doorway line through the numeric fields (the accessible alternative to dragging). */
export async function setLine(page: Page, line: { ax: number; ay: number; bx: number; by: number }): Promise<void> {
  const fields: Array<[string, number]> = [
    ['Point A across (%)', line.ax],
    ['Point A down (%)', line.ay],
    ['Point B across (%)', line.bx],
    ['Point B down (%)', line.by],
  ];
  for (const [label, value] of fields) await page.getByLabel(label).fill(String(value));
}
