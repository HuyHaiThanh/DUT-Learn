import { test as base, expect, type Page } from '@playwright/test';
import { mode, password } from './helpers';

// The first-run tour (UX9) would cover the pages these flows drive; it has its own unit tests.
const noTour = () => { try { localStorage.setItem('dutlearn:tour:off', '1'); } catch { /* storage off */ } };

function watchPage(page: Page, expectedHttpErrors: number[]) {
  const errors: string[] = [];
  void page.addInitScript(noTour);
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() !== 'error') return;
    const text = message.text();
    if (/^Failed to load resource: the server responded with a status of /.test(text)
      && expectedHttpErrors.some(status => text.includes(`status of ${status} `))) return;
    errors.push(text);
  });
  return errors;
}

type Fixtures = { consoleGuard: void; expectedHttpErrors: number[]; lecturerPage: Page };
export const test = base.extend<Fixtures>({
  expectedHttpErrors: [[], { option: true }],
  lecturerPage: async ({ browser, viewport }, provide) => {
    const context = await browser.newContext({ baseURL: 'http://127.0.0.1:5180', viewport });
    const page = await context.newPage();
    const errors = watchPage(page, []);
    try {
      await provide(page);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Không tràn ngang ở cửa sổ GV').toBe(true);
      expect(errors, 'Không có lỗi console ở cửa sổ GV').toEqual([]);
    } finally { await context.close(); }
  },
  consoleGuard: [async ({ page, request, playwright, expectedHttpErrors }, use, info) => {
    // Suppress only Edge's resource diagnostic for deliberately triggered statuses.
    const errors = watchPage(page, expectedHttpErrors);
    await mode(request, 'ok');
    try {
      await use();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Không tràn ngang').toBe(true);
      expect(errors, 'Không có lỗi console hoặc JavaScript ngoài ca lỗi chủ động').toEqual([]);
    } finally {
      await mode(request, 'ok');
      // Identical fixture chunks must not accumulate past dense retrieval's
      // candidate window (20), otherwise a later viewport can cite an older copy.
      const versions = info.annotations.filter(a => a.type === 'e2e-published-version').map(a => a.description!);
      if (versions.length) {
        const api = await playwright.request.newContext({ baseURL: 'http://127.0.0.1:5180', extraHTTPHeaders: { 'X-DUT-CSRF': '1' } });
        try {
          expect((await api.post('/api/auth/login', { data: { email: 'gv1@dutlearn.local', password } })).ok()).toBeTruthy();
          for (const id of versions) {
            const detail = await api.get(`/api/material-versions/${id}`);
            expect(detail.ok()).toBeTruthy();
            if ((await detail.json()).status !== 'revoked') {
              expect((await api.post(`/api/material-versions/${id}/revoke`)).ok()).toBeTruthy();
            }
          }
        } finally { await api.dispose(); }
      }
    }
  }, { auto: true }],
});
export { expect };
