import { test, expect } from './fixtures';
import { ask, assistant, cited, confirm, login, material, reader } from './helpers';

test.use({ expectedHttpErrors: [404, 410] });
test('Thu hồi: nguồn cũ bị chặn, hỏi lại và lịch sử không lộ nguồn', async ({ page, lecturerPage: lecturer }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  expect((await ask(page)).ok()).toBeTruthy();
  const sources = await cited(page);
  await expect(sources).toContainText(item.title);
  await login(lecturer, 'gv1');
  await lecturer.goto(`/lop/${item.classId}`);
  await lecturer.getByRole('button', { name: `Thu hồi: ${item.title}, phiên bản 1`, exact: true }).click();
  await confirm(lecturer, 'Thu hồi học liệu');
  await sources.getByRole('button', { name: 'Nguồn 1, trang 1', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Trợ giảng', exact: true })).toContainText('Nguồn này đã bị thu hồi hoặc thay thế.');
  await page.getByRole('button', { name: 'Lịch sử hỏi đáp', exact: true }).click();
  await assistant(page);
  await expect(page.getByRole('list', { name: 'Nguồn trích dẫn' })).toHaveCount(0);
  await expect(page.getByLabel('Luồng hỏi đáp')).toContainText('Câu trả lời này dựa trên nguồn đã được thay thế hoặc thu hồi.');
  const response = await ask(page);
  // I1: the open material is no longer readable, so the server hides it (404)
  // instead of answering in its context; the UI must explain this clearly.
  expect(response.status(), 'Hỏi trong ngữ cảnh học liệu đã thu hồi phải bị chặn').toBe(404);
  await expect(page.getByRole('region', { name: 'Trợ giảng', exact: true })).toContainText('không còn hiệu lực với bạn');
  await expect(page.getByRole('region', { name: 'Trợ giảng', exact: true })).not.toContainText('Không thể gửi câu hỏi');
});
