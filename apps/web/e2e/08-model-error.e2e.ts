import { test, expect } from './fixtures';
import { ask, cited, material, mode, reader } from './helpers';

test.use({ expectedHttpErrors: [503, 504] });
test('Mô hình lỗi: mất kết nối, thử lại thành công và hết thời gian', async ({ page, request }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  await mode(request, 'down');
  expect((await ask(page)).status()).toBe(503);
  await expect(page.getByRole('alert')).toContainText('Trợ giảng tạm thời không sẵn sàng.');
  await mode(request, 'ok');
  const retried = page.waitForResponse(r => r.url().endsWith('/api/tutor/ask'));
  await page.getByRole('button', { name: 'Thử lại', exact: true }).click();
  expect((await retried).ok()).toBeTruthy();
  await cited(page);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await mode(request, 'slow');
  expect((await ask(page)).status()).toBe(504);
  await expect(page.getByRole('alert')).toContainText('Trợ giảng phản hồi quá lâu, hãy thử lại.');
  await expect(page.getByRole('button', { name: 'Thử lại', exact: true })).toBeVisible();
});
