import { test, expect } from './fixtures';
import { ask, cited, material, reader } from './helpers';

test('Gợi ý: dẫn dắt từng bước có nguồn và không chứa mã lời giải', async ({ page }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  await page.getByRole('button', { name: 'Dẫn dắt từng bước', exact: true }).click();
  const response = await ask(page);
  expect(response.ok()).toBeTruthy();
  const answer: { answer: string } = await response.json();
  expect(answer.answer).not.toContain('```');
  await expect(page.getByLabel('Luồng hỏi đáp')).toContainText('Bạn thử giải thích');
  await cited(page);
});
