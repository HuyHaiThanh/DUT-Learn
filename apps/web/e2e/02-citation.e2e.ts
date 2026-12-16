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
