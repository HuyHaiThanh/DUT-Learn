import { test, expect } from './fixtures';
import { classroom, login, unique } from './helpers';

test('Phiên luyện tập: sinh viên làm hết phiên và thấy tổng kết', async ({ page }, info) => {
  await login(page, 'gv1');
  const classId = await classroom(page);
  const stem = unique(info, 'Vòng lặp for dùng để làm gì?');
  await page.goto(`/lop/${classId}/luyen-tap`);
  await page.getByRole('button', { name: 'Thêm câu hỏi', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Thêm câu hỏi', exact: true });
  await dialog.getByLabel('Đề bài', { exact: true }).fill(stem);
  await dialog.getByLabel('Phương án 1', { exact: true }).fill('Lặp lại một khối lệnh');
  await dialog.getByLabel('Phương án 2', { exact: true }).fill('Khai báo hằng số');
  await dialog.getByLabel('Đáp án đúng 1', { exact: true }).check();
  await dialog.getByRole('button', { name: 'Lưu câu hỏi', exact: true }).click();
  await expect(dialog).toBeHidden();
  const card = page.getByRole('article').filter({ has: page.getByRole('heading', { name: stem, exact: true }) });
  await card.getByRole('button', { name: 'Công bố', exact: true }).click();
  await expect(card.getByRole('button', { name: 'Ngừng dùng', exact: true })).toBeVisible();

  await login(page, 'sv1');
  await page.goto(`/lop/${classId}/luyen-tap`);
  await page.getByRole('button', { name: /^Bắt đầu phiên \(\d+ câu\)$/ }).click();
  const session = page.getByRole('region', { name: 'Phiên luyện tập', exact: true });
  await expect(session.getByRole('list', { name: 'Tiến độ phiên' })).toBeVisible();
  const summary = page.getByRole('heading', { name: /^(Đúng \d+\/\d+ câu|Chưa có câu nào được chấm)$/ });
  for (let i = 0; i < 10 && !(await summary.isVisible()); i++) {
    const step = page.getByRole('article', { name: /^Câu \d+ trên \d+$/ });
    const ours = step.getByRole('radio', { name: /Lặp lại một khối lệnh/ });
    if (await ours.count()) {
      await ours.check();
      await step.getByRole('button', { name: 'Kiểm tra', exact: true }).click();
      await expect(step.getByRole('region', { name: 'Kết quả câu này' })).toContainText('Đúng');
      await step.getByRole('button', { name: /^(Câu tiếp|Xem kết quả)$/ }).click();
    } else {
      await step.getByRole('button', { name: 'Bỏ qua', exact: true }).click();
    }
  }
  await expect(summary).toBeVisible();
  await expect(summary).toBeFocused();
  await expect(page.getByRole('button', { name: 'Phiên mới', exact: true })).toBeVisible();
});

test('Giảng viên: việc cần xử lý, bảng điểm và tệp CSV', async ({ page }) => {
  await login(page, 'gv1');
  const classId = await classroom(page);
  await page.goto(`/lop/${classId}`);
  await expect(page.getByRole('heading', { name: 'Việc cần xử lý', exact: true })).toBeVisible();
  await page.goto(`/lop/${classId}/bang-diem`);
  await expect(page.getByRole('heading', { name: 'Bảng điểm', exact: true })).toBeVisible();
  const exportLink = page.getByRole('link', { name: 'Xuất CSV', exact: true });
  const href = await exportLink.getAttribute('href');
  expect(href).toBe(`/api/classes/${classId}/gradebook.csv`);
  const csv = await page.request.get(href!);
  expect(csv.ok()).toBeTruthy();
  expect(csv.headers()['content-disposition']).toMatch(/attachment; filename="?bang-diem-/);
  expect((await csv.text()).replace(/^\uFEFF/, '').split(/\r?\n/)[0]).toMatch(/^ma_sv,ho_ten,email,/);

  await login(page, 'sv1');
  // Sinh viên không có bảng điểm lớp: máy chủ từ chối, không chỉ ẩn tab.
  expect((await page.request.get(`/api/classes/${classId}/gradebook`)).status()).toBe(403);
});

test('Quản trị: xem trước nhập danh sách lớp từ CSV, không ghi gì', async ({ page }, info) => {
  await login(page, 'gv1');
  const classId = await classroom(page);
  await login(page, 'admin');
  await page.goto(`/quan-tri/lop-hoc-phan/${classId}`);
  const fresh = `e2e.${info.workerIndex}.${Date.now()}@dutlearn.local`;
  const body = `email,full_name,role\nsv1@dutlearn.local,Sinh viên một,student\n${fresh},Người Mới E2E,student\n`;
  await page.getByLabel('Tệp CSV', { exact: true }).setInputFiles({ name: 'lop.csv', mimeType: 'text/csv', buffer: Buffer.from(body, 'utf-8') });
  await page.getByRole('button', { name: 'Xem trước', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'tài khoản mới' })).toHaveText('1 tài khoản mới · 0 ghi danh · 1 đã là thành viên · 0 dòng lỗi');
  const table = page.getByRole('region', { name: 'Xem trước danh sách' });
  await expect(table.getByRole('row')).toHaveCount(3);
  await expect(page.getByRole('button', { name: 'Xác nhận nhập 1 người', exact: true })).toBeVisible();
  // Xem trước không tạo tài khoản.
  const users = await page.request.get('/api/admin/users');
  expect(users.ok()).toBeTruthy();
  expect(JSON.stringify(await users.json())).not.toContain(fresh);
});
