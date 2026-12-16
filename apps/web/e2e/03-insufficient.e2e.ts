import { test, expect } from './fixtures';
import { ask, material, questions, reader } from './helpers';

test('Thiếu căn cứ: câu hỏi nấu ăn không có trích dẫn', async ({ page }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  expect((await ask(page, questions.outside)).ok()).toBeTruthy();
  await expect(page.getByLabel('Luồng hỏi đáp')).toContainText('Học liệu chưa đủ căn cứ');
  await expect(page.getByRole('list', { name: 'Nguồn trích dẫn' })).toHaveCount(0);
});
