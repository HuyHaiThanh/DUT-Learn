import AxeBuilder from '@axe-core/playwright';
import { test, expect } from './fixtures';
import { classroom, login, material } from './helpers';
import type { Page } from '@playwright/test';

// Automated WCAG 2.1 A/AA checks with axe-core on each role's main pages. This catches only what
// rules can see (names, roles, contrast, landmarks); it is not a screen reader or user test.
async function scan(page: Page, path: string, open?: () => Promise<void>) {
  if (path) await page.goto(path);
  await expect(page.locator('.spinner')).toHaveCount(0, { timeout: 30_000 });
  if (open) await open();
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  const found = result.violations.map(v => `${v.id} (${v.impact}): ${v.nodes.map(n => n.target.join(' ')).join(', ')}`);
  expect(found, `axe trên ${path || page.url()}`).toEqual([]);
}

test.use({ expectedHttpErrors: [401] });
test('Truy cập: axe không báo vi phạm WCAG 2.1 A/AA trên các trang chính của từng vai trò', async ({ page }, info) => {
  test.setTimeout(240_000);
  const item = await material(page, info);
  await page.context().clearCookies();
  await scan(page, '/');
  await scan(page, '/login');

  await login(page, 'sv1');
  for (const path of ['/hoc', `/lop/${item.classId}`, `/lop/${item.classId}/bai-tap`, `/lop/${item.classId}/luyen-tap`, `/lop/${item.classId}/tien-do`]) await scan(page, path);
  await scan(page, `/doc/${item.versionId}?page=1`);

  await login(page, 'gv1');
  const classId = await classroom(page);
  for (const path of ['/giang-day', `/lop/${classId}`, `/lop/${classId}/bai-tap`, `/lop/${classId}/tien-do`]) await scan(page, path);
  await scan(page, `/lop/${classId}/luyen-tap`, async () => {
    await page.getByRole('button', { name: 'AI đề xuất câu hỏi', exact: true }).click();
    await expect(page.getByRole('dialog', { name: 'AI đề xuất câu hỏi' })).toBeVisible();
  });
  await page.keyboard.press('Escape');
  await scan(page, '', async () => {
    await page.locator('.user-trigger').click();
    await expect(page.getByRole('menu')).toBeVisible();
  });
  await page.keyboard.press('Escape');

  await login(page, 'admin');
  for (const path of ['/quan-tri/nguoi-dung', '/quan-tri/hoc-phan', '/quan-tri/lop-hoc-phan']) await scan(page, path);
});
