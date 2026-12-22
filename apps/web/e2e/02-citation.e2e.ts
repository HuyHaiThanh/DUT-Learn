import { test, expect } from './fixtures';
import { ask, cited, material, reader } from './helpers';

test('Hỏi có nguồn: mở đúng phiên bản và trang trích dẫn', async ({ page }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  expect((await ask(page)).ok()).toBeTruthy();
  const sources = await cited(page);
  await expect(sources).toContainText(item.title);
  await sources.getByRole('button', { name: 'Nguồn 1, trang 1', exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/doc/${item.versionId}\\?page=1&hl=\\d+-\\d+`));
  await expect(page.getByRole('region', { name: 'Đang xem nguồn', exact: true })).toContainText('trang 1');
  await expect(page.getByRole('heading', { name: item.title, exact: true })).toBeVisible();
});

test('Hội thoại dài cuộn trong khung trợ giảng, không kéo dài cả trang', async ({ page, viewport }, info) => {
  test.skip((viewport?.width ?? 0) <= 960, 'Màn hẹp dùng bố cục thẻ, trang được phép cuộn');
  const item = await material(page, info);
  await reader(page, item);
  for (let i = 0; i < 3; i++) {
    expect((await ask(page)).ok()).toBeTruthy();
    await expect(page.getByRole('list', { name: 'Nguồn trích dẫn', exact: true })).toHaveCount(i + 1);
  }
  const height = await page.evaluate(() => ({
    list: document.querySelector('.tutor-messages')!.scrollHeight, page: document.documentElement.scrollHeight, window: innerHeight,
  }));
  expect(height.list, 'Hội thoại phải đủ dài để kiểm').toBeGreaterThan(height.window);
  expect(height.page).toBeLessThanOrEqual(height.window);
});
