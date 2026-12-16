import { test, expect } from './fixtures';
import { material, reader } from './helpers';

test('Học liệu: tải MD, xử lý thật và công bố cho sinh viên', async ({ page }, info) => {
  const item = await material(page, info);
  await reader(page, item);
  const documentTab = page.getByRole('tab', { name: 'Tài liệu', exact: true });
  if (await documentTab.isVisible()) await documentTab.click();
  await expect(page.getByRole('region', { name: 'Văn bản trang', exact: true })).toContainText('Con trỏ trong C');
});
