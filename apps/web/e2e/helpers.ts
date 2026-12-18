import { expect, type Page, type APIRequestContext, type TestInfo } from '@playwright/test';
import questions from './fixtures/questions.json' with { type: 'json' };

export { questions };
export const password = 'e2e-only-password';
export const unique = (info: TestInfo, label: string) => `T26 ${label} ${info.project.name} ${Date.now()} ${info.testId.slice(-8)}`;

export async function login(page: Page, account: 'gv1' | 'gv2' | 'sv1' | 'admin') {
  await page.goto('/login');
  await page.context().clearCookies();
  await page.getByLabel('Email', { exact: true }).fill(`${account}@dutlearn.local`);
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

export async function classroom(page: Page, code = 'KTLT-01') {
  const response = await page.request.get('/api/classes');
  expect(response.ok()).toBeTruthy();
  const rows: { id: string; code: string }[] = await response.json();
  const row = rows.find(c => c.code === code);
  expect(row, `Tài khoản seed phải có lớp ${code}`).toBeDefined();
  return row!.id;
}

export async function confirm(page: Page, title: string) {
  const dialog = page.getByRole('dialog', { name: title, exact: true });
  await dialog.getByRole('button', { name: 'Xác nhận', exact: true }).click();
  await expect(dialog).toBeHidden();
}

export async function material(page: Page, info: TestInfo) {
  await login(page, 'gv1');
  const classId = await classroom(page);
  await page.goto(`/lop/${classId}`);
  const title = unique(info, 'Con trỏ');
  await page.getByRole('button', { name: 'Tải học liệu', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Tải học liệu', exact: true });
  await dialog.getByLabel('Tệp học liệu').setInputFiles('e2e/fixtures/con-tro.md');
  await dialog.getByLabel('Tiêu đề', { exact: true }).fill(title);
  const uploaded = page.waitForResponse(r => r.url().endsWith(`/classes/${classId}/materials`) && r.request().method() === 'POST');
  await dialog.getByRole('button', { name: 'Tải lên', exact: true }).click();
  const response = await uploaded;
  expect(response.status()).toBe(201);
  const data: { material: { id: string }; version: { id: string } } = await response.json();
  await expect(dialog).toBeHidden();
  // The publish button appears only after the real ingest worker reaches ready.
  await page.getByRole('button', { name: `Công bố: ${title}, phiên bản 1`, exact: true }).click({ timeout: 120_000 });
  await confirm(page, 'Công bố học liệu');
  info.annotations.push({ type: 'e2e-published-version', description: data.version.id });
  await expect(page.getByRole('button', { name: `Thu hồi: ${title}, phiên bản 1`, exact: true })).toBeVisible();
  return { classId, title, materialId: data.material.id, versionId: data.version.id };
}

export async function reader(page: Page, item: { classId: string; title: string; versionId: string }) {
  await login(page, 'sv1');
  await page.goto(`/lop/${item.classId}`);
  await page.getByRole('link', { name: new RegExp(item.title) }).click();
  await expect(page).toHaveURL(new RegExp(`/doc/${item.versionId}\\?page=1`));
  await expect(page.getByRole('heading', { name: item.title, exact: true })).toBeVisible();
  await expect(page).toHaveTitle(`${item.title} — DUTLearn`); // RV43
  await assistant(page);
}

export async function assistant(page: Page) {
  const tab = page.getByRole('tab', { name: 'Trợ giảng', exact: true });
  if (await tab.isVisible()) await tab.click();
  await expect(page.getByLabel('Câu hỏi cho trợ giảng', { exact: true })).toBeVisible();
}

/** Waits for the tutor answer; an aborted or failed request fails fast with its reason
 * instead of surfacing as the 120 s test timeout (seen once on 17/12/2026). */
export function tutorResponse(page: Page) {
  const isAsk = (url: string) => url.endsWith('/api/tutor/ask');
  const failed = page.waitForEvent('requestfailed', { predicate: r => isAsk(r.url()), timeout: 0 })
    .then(r => { throw new Error(`/api/tutor/ask failed in the browser: ${r.failure()?.errorText ?? 'unknown'}`); });
  return Promise.race([page.waitForResponse(r => isAsk(r.url())), failed]);
}

export async function ask(page: Page, question = questions.answer) {
  await page.getByLabel('Câu hỏi cho trợ giảng', { exact: true }).fill(question);
  const response = tutorResponse(page);
  await page.getByRole('button', { name: 'Hỏi', exact: true }).click();
  return response;
}

export async function cited(page: Page) {
  const sources = page.getByRole('list', { name: 'Nguồn trích dẫn', exact: true }).last();
  await expect(sources).toBeVisible();
  return sources;
}

export async function mode(request: APIRequestContext, value: 'ok' | 'down' | 'slow' | 'hold') {
  const response = await request.post('http://127.0.0.1:11500/__control', { data: { mode: value } });
  expect(response.ok()).toBeTruthy();
}
