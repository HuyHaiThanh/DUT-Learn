import { test, expect } from './fixtures';
import { material, reader } from './helpers';

test('Học liệu: tải MD, xử lý thật và công bố cho sinh viên', async ({ page }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  const documentTab = page.getByRole('tab', { name: 'Học liệu', exact: true });
  if (await documentTab.isVisible()) await documentTab.click();
  await expect(page.getByRole('region', { name: 'Văn bản trang', exact: true })).toContainText('Con trỏ trong C');
  // RV58: the Markdown heading is the material's table of contents, served under the read rule.
  await page.getByRole('button', { name: 'Mục lục', exact: true }).click();
  const heading = page.getByRole('menuitem', { name: /^Con trỏ trong C/ });
  await expect(heading).toHaveAttribute('aria-current', 'true');
  await page.keyboard.press('Escape');
});
