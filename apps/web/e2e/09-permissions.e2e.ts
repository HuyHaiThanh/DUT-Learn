import { test, expect } from './fixtures';
import { classroom, login, material } from './helpers';

test.use({ expectedHttpErrors: [404] });
test('Quyền: sinh viên không thấy thao tác GV và lớp ngoài bị ẩn', async ({ page }, info) => {
  const item = await material(page, info);
  await login(page, 'gv2');
  const outside = await classroom(page, 'KTLT-02');
  await login(page, 'sv1');
  await page.goto(`/lop/${item.classId}`);
  await expect(page.getByRole('link', { name: new RegExp(item.title) })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Tải học liệu', exact: true })).toHaveCount(0);
  await page.getByRole('link', { name: 'Luyện tập', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Luyện tập', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'AI đề xuất câu hỏi', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Thêm câu hỏi', exact: true })).toHaveCount(0);
  await page.getByRole('link', { name: 'Bài tập', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Bài tập', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /Tạo bài tập|Công bố điểm|Lưu nháp/ })).toHaveCount(0);
  // RV42: in-app navigation moves focus to the new page's heading, not left on the old link.
  const menu = page.getByRole('button', { name: 'Menu', exact: true });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Học tập', exact: true }).click();
  await expect(page).toHaveURL(/\/hoc$/);
  await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeFocused();
  await page.goto(`/lop/${outside}`);
  await expect(page.getByRole('alert')).toHaveText('Không tìm thấy lớp hoặc bạn không có quyền xem.');
  await expect(page.getByRole('main')).not.toContainText('KTLT-02');
  await expect(page.getByRole('navigation', { name: 'Nội dung lớp' })).toHaveCount(0);
});
