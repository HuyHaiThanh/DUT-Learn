import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider, focusManager } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { LecturerPractice, StudentPractice } from './Practice';
import type { LecturerQuestion, StudentQuestion } from './types';

const student: StudentQuestion = { id: 'q1', kind: 'mcq', stem: '1 + 1?', options: ['1', '2'], lesson_id: null, my_attempts: 0, my_last_correct: null };
const lecturer: LecturerQuestion = { ...student, answer_key: '1', explanation: 'Một cộng một bằng hai.', origin: 'lecturer', status: 'draft', supersedes_id: null, source: null };
const result = { attempt_id: 'a1', is_correct: true, answer_key: '1', explanation: 'Một cộng một bằng hai.', submitted_at: '2026-11-24T12:00:00Z' };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function setup(role: 'student' | 'lecturer', items: StudentQuestion[] | LecturerQuestion[], write?: (path: string, init: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => init.method ? write?.(path, init) ?? response(lecturer) : response(path.endsWith('/reports') ? [] : items));
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{role === 'lecturer' ? <LecturerPractice classId="c1" userId="u1" lessons={[{ id: 'l1', title: 'Bài một', position: 0, is_published: true }]} /> : <StudentPractice classId="c1" userId="u1" />}</MemoryRouter></QueryClientProvider>);
  return Object.assign(mock, { client });
}
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

function setupGeneration(write: () => Response | Promise<Response>, materials: { id: string; title: string; active_version_id: string; page_count?: number }[] = [{ id: 'm1', title: 'Học liệu một', active_version_id: 'v1' }], entries: { level: number; title: string; page_index: number; page_end: number }[] = []) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => {
    if (init.method) return write();
    if (path.endsWith('/outline')) return response({ entries });
    return response(path.endsWith('/materials') ? materials : []);
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><LecturerPractice classId="c1" userId="u1" lessons={[]} /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'AI đề xuất câu hỏi' }));
  return mock;
}

it('AI gửi số nguyên, khóa nút chờ, nạp lại danh sách và báo số câu đã tạo', async () => {
  let finish!: (value: Response) => void;
  const mock = setupGeneration(() => new Promise<Response>(resolve => { finish = resolve; }));
  await screen.findByRole('option', { name: 'Học liệu một' });
  fireEvent.change(screen.getByLabelText('Từ trang'), { target: { value: '2' } });
  fireEvent.change(screen.getByLabelText('Đến trang'), { target: { value: '8' } });
  fireEvent.change(screen.getByLabelText('Số câu'), { target: { value: '2' } });
  fireEvent.click(screen.getByRole('button', { name: 'Tạo câu nháp' }));
  expect(await screen.findByText('Đang soạn câu hỏi… có thể mất đến một phút')).toHaveAttribute('aria-live', 'polite');
  expect(screen.getByRole('button', { name: 'Tạo câu nháp' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Hủy' })).toBeDisabled();
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method)!;
  expect(path).toBe('/api/classes/c1/practice/generate');
  expect(JSON.parse(String(init?.body))).toEqual({ material_id: 'm1', page_from: 2, page_to: 8, count: 2 });
  finish(response({ created: [lecturer, lecturer], requested: 3, skipped: 1, model: 'fake', prompt_version: 'practice-v2' }));
  expect(await screen.findByText('Đã tạo 2 câu nháp. Bỏ qua 1 đoạn không tạo được câu hợp lệ.')).toBeInTheDocument();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(mock.mock.calls.filter(([path, init]) => path.includes('/practice?') && !init?.method).length).toBeGreaterThan(1);
});

it('the AI dialog shows the page count and says why it cannot create drafts', async () => {
  const mock = setupGeneration(() => response({}), [{ id: 'm1', title: 'Học liệu một', active_version_id: 'v1', page_count: 12 }]);
  await screen.findByRole('option', { name: 'Học liệu một' });
  expect(screen.getByText(/^Học liệu có 12 trang\./)).toBeInTheDocument();
  expect(screen.getByLabelText('Từ trang')).toHaveAccessibleDescription(/Học liệu có 12 trang/);
  const create = screen.getByRole('button', { name: 'Tạo câu nháp' });
  expect(create).toBeEnabled();
  for (const [from, to, reason] of [[13, 13, 'Học liệu chỉ có 12 trang.'], [5, 4, '"Đến trang" phải không nhỏ hơn "Từ trang".'], [1, 31, 'Mỗi lần chọn tối đa 30 trang.']] as const) {
    fireEvent.change(screen.getByLabelText('Từ trang'), { target: { value: String(from) } });
    fireEvent.change(screen.getByLabelText('Đến trang'), { target: { value: String(to) } });
    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(create).toBeDisabled();
  }
  fireEvent.change(screen.getByLabelText('Số câu'), { target: { value: '' } });
  expect(screen.getByText('Nhập đủ số trang và số câu.')).toBeInTheDocument();
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
});

it('a material shorter than the default range fits the range and says why a longer one is refused', async () => {
  setupGeneration(() => response({}), [{ id: 'm1', title: 'Học liệu ngắn', active_version_id: 'v1', page_count: 4 }]);
  await screen.findByRole('option', { name: 'Học liệu ngắn' });
  expect(screen.getByLabelText('Từ trang')).toHaveValue(1);
  expect(screen.getByLabelText('Đến trang')).toHaveValue(4);
  expect(screen.getByRole('button', { name: 'Tạo câu nháp' })).toBeEnabled();
  fireEvent.change(screen.getByLabelText('Đến trang'), { target: { value: '5' } });
  expect(screen.getByText('Học liệu chỉ có 4 trang.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Tạo câu nháp' })).toBeDisabled();
});

it('a chapter from the table of contents fills in the page range, capped at 30 pages', async () => {
  const mock = setupGeneration(() => response({}), undefined, [
    { level: 1, title: 'Phần II', page_index: 20, page_end: 99 },
    { level: 2, title: 'Chương V', page_index: 98, page_end: 114 },
    { level: 3, title: 'Bài tập', page_index: 112, page_end: 114 },
  ]);
  const select = await screen.findByLabelText('Theo mục lục');
  expect(mock.mock.calls.some(([path]) => path === '/api/material-versions/v1/outline')).toBe(true);
  expect([...select.querySelectorAll('option')].map(o => o.textContent)).toEqual(['Tự chọn khoảng trang', 'Phần II (tr. 21–50, 30 trang đầu)', '— Chương V (tr. 99–115)']);
  fireEvent.change(select, { target: { value: '1' } });
  expect(screen.getByLabelText('Từ trang')).toHaveValue(99);
  expect(screen.getByLabelText('Đến trang')).toHaveValue(115);
  fireEvent.change(select, { target: { value: '0' } });
  expect(screen.getByLabelText('Đến trang')).toHaveValue(50);
  expect(screen.getByRole('button', { name: 'Tạo câu nháp' })).toBeEnabled();
  fireEvent.change(screen.getByLabelText('Từ trang'), { target: { value: '22' } });
  expect(select).toHaveValue('');
});

it('a chapter longer than 30 pages also lists its sections, so its last pages can be chosen', async () => {
  setupGeneration(() => response({}), undefined, [
    { level: 2, title: 'Chương IV', page_index: 61, page_end: 97 },
    { level: 3, title: 'Mục tiêu', page_index: 61, page_end: 61 },
    { level: 3, title: 'Khối lệnh', page_index: 62, page_end: 81 },
    { level: 3, title: 'Vòng lặp', page_index: 82, page_end: 95 },
    { level: 2, title: 'Chương V', page_index: 98, page_end: 114 },
    { level: 3, title: 'Hàm', page_index: 99, page_end: 114 },
  ]);
  const select = await screen.findByLabelText('Theo mục lục');
  expect([...select.querySelectorAll('option')].map(o => o.textContent)).toEqual([
    'Tự chọn khoảng trang',
    '— Chương IV (tr. 62–91, 30 trang đầu)',
    '— — Mục tiêu (tr. 62)',
    '— — Khối lệnh (tr. 63–82)',
    '— — Vòng lặp (tr. 83–96)',
    '— Chương V (tr. 99–115)',
  ]);
  fireEvent.change(select, { target: { value: '3' } });
  expect(screen.getByLabelText('Từ trang')).toHaveValue(83);
  expect(screen.getByLabelText('Đến trang')).toHaveValue(96);
});

it('Esc đóng hộp thoại trong lúc chờ, request vẫn cập nhật danh sách', async () => {
  let finish!: (value: Response) => void;
  const mock = setupGeneration(() => new Promise<Response>(resolve => { finish = resolve; }));
  await screen.findByRole('option', { name: 'Học liệu một' });
  fireEvent.click(screen.getByRole('button', { name: 'Tạo câu nháp' }));
  await screen.findByText('Đang soạn câu hỏi… có thể mất đến một phút');
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape', code: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  finish(response({ created: [lecturer], requested: 1, skipped: 0 }));
  await screen.findByText('Đã tạo 1 câu nháp.');
  expect(mock.mock.calls.filter(([path, init]) => path.includes('/practice?') && !init?.method).length).toBeGreaterThan(1);
});

it.each([
  [200, 'AI chưa tạo được câu hợp lệ từ khoảng trang này. Hãy thử khoảng trang khác.'],
  [503, 'Trợ giảng AI đang tắt. Thử lại sau.'],
  [504, 'AI phản hồi quá lâu. Thử lại với ít câu hơn.'],
  [429, 'AI đang bận. Thử lại sau ít phút.'],
  [409, 'Nguồn đã được thu hồi.'],
  [422, 'Không có đoạn phù hợp.'],
])('AI kết quả %s giữ hộp thoại và hiện thông báo', async (status, message) => {
  setupGeneration(() => response(status === 200 ? { created: [], requested: 3, skipped: 3 } : { error: { code: status === 422 ? 'no_source_chunks' : 'source_changed', message } }, status));
  await screen.findByRole('option', { name: 'Học liệu một' });
  fireEvent.click(screen.getByRole('button', { name: 'Tạo câu nháp' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(message);
  expect(screen.getByRole('dialog')).toBeInTheDocument();
});

it('không có học liệu công bố thì khóa tạo câu', async () => {
  setupGeneration(() => response({}), []);
  await screen.findByText('Lớp chưa có học liệu đã công bố.');
  expect(screen.getByRole('button', { name: 'Tạo câu nháp' })).toBeDisabled();
});

it('a draft shows every option with the key marked in words, and the explanation, before approval', async () => {
  setup('lecturer', [
    { ...lecturer, origin: 'ai', options: ['1', '2', '3'] },
    { ...lecturer, id: 'q2', stem: 'Đã dùng?', status: 'published' },
    { ...lecturer, id: 'q3', kind: 'short', stem: 'Giải thích?', options: null, answer_key: 'Vì một cộng một bằng hai.', explanation: '', status: 'draft' },
  ]);
  const draft = (await screen.findByRole('heading', { name: '1 + 1?' })).closest('article')!;
  const options = within(draft).getAllByRole('listitem');
  expect(options.map(o => o.textContent)).toEqual(['A1', 'B2Đáp án', 'C3']);
  expect(within(draft).getByText('Một cộng một bằng hai.')).toBeVisible();
  const short = screen.getByRole('heading', { name: 'Giải thích?' }).closest('article')!;
  expect(within(short).getByText('Đáp án mẫu')).toBeVisible();
  expect(within(short).getByText('Vì một cộng một bằng hai.')).toBeVisible();
  expect(within(short).getByText('Chưa có giải thích.')).toBeVisible();
  // A question in use keeps its card short: the answer is one click away.
  const published = screen.getByRole('heading', { name: 'Đã dùng?' }).closest('article')!;
  const summary = within(published).getByText('Đáp án và giải thích');
  expect(summary.closest('details')).not.toHaveAttribute('open');
  fireEvent.click(summary);
  expect(summary.closest('details')).toHaveAttribute('open');
});

it.each(['draft', 'approved'] as const)('nguồn AI đổi khóa thao tác %s, giữ sửa/xóa và link trang', async status => {
  setup('lecturer', [{ ...lecturer, origin: 'ai', status, source: { material_id: 'm1', material_title: 'Học liệu một', version_id: 'v1', page_index: 2, page_label: 'iii', is_current: false } }]);
  const link = await screen.findByRole('link', { name: 'Nguồn: Học liệu một, trang iii' });
  expect(link).toHaveAttribute('href', '/doc/v1?page=3');
  expect(link).not.toHaveAttribute('target');
  expect(screen.getByText('Nguồn đã thay đổi')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: status === 'draft' ? 'Duyệt' : 'Công bố' })).toBeDisabled();
  expect(screen.getByRole('button', { name: status === 'draft' ? 'Duyệt' : 'Công bố' })).toHaveAttribute('title');
  expect(screen.getByRole('button', { name: 'Sửa' })).toBeEnabled();
  expect(screen.getByRole('button', { name: `Xóa câu nháp: ${lecturer.stem}` })).toBeEnabled();
});

it('SV không có nút AI đề xuất câu hỏi', async () => {
  setup('student', [student]);
  await screen.findByText(student.stem);
  expect(screen.queryByRole('button', { name: 'AI đề xuất câu hỏi' })).not.toBeInTheDocument();
});

it.each([204, 409])('xóa câu nháp qua xác nhận, kết quả %s', async status => {
  const mock = setup('lecturer', [lecturer], () => status === 204 ? new Response(null, { status }) : response({ error: { code: 'invalid_transition', message: 'Câu hỏi đang được sử dụng.' } }, status));
  fireEvent.click(await screen.findByRole('button', { name: `Xóa câu nháp: ${lecturer.stem}` }));
  expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  if (status === 409) expect(await screen.findByRole('alert')).toHaveTextContent('Câu hỏi đang được sử dụng.');
  else await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(mock.mock.calls.find(([, init]) => init?.method === 'DELETE')?.[0]).toBe('/api/practice/q1');
});

it('renders C options and backticks as code without revealing answers', async () => {
  setup('student', [{ ...student, stem: 'Giá trị của `p`?', options: ['int *p = &a;', 'Dùng `p` để đọc'] }]);
  const option = await screen.findByRole('radio', { name: 'int *p = &a;' });
  expect(option.closest('label')?.querySelector('code')).toHaveTextContent('int *p = &a;');
  // jsdom treats <code> as block when computing accessible names and inserts spaces around it.
  expect(screen.getByRole('group', { name: /^Giá trị của\s*p\s*\?$/ }).querySelector('legend code')).toHaveTextContent('p');
  expect(screen.getByRole('radio', { name: /^Dùng\s*p\s*để đọc$/ }).closest('label')?.querySelector('code')).toHaveTextContent('p');
  expect(screen.queryByText('Đáp án đúng')).not.toBeInTheDocument();
  expect(screen.queryByText('Giải thích')).not.toBeInTheDocument();
});

it.each(['mcq', 'short'] as const)('renders backticks in %s stems while preserving unmarked seeded code', async kind => {
  setup('student', [{ ...student, kind, stem: 'Xét `int x = 3;` và int *p = &x;', options: kind === 'mcq' ? student.options : null }]);
  const stem = (await screen.findByText('int x = 3;')).closest('.practice-stem')!;
  expect(stem.querySelector('code')).toHaveTextContent('int x = 3;');
  expect(stem).toHaveTextContent('và int *p = &x;');
  expect(stem.querySelectorAll('code')).toHaveLength(1);
  expect(screen.queryByText('Đáp án đúng')).not.toBeInTheDocument();
});

it('renders backticks in the lecturer question preview', async () => {
  setup('lecturer', [{ ...lecturer, stem: 'Giá trị của `x`?' }]);
  const title = await screen.findByRole('heading', { name: /^Giá trị của\s*x\s*\?$/ });
  expect(title.querySelector('code')).toHaveTextContent('x');
});

it('GV tạo trắc nghiệm gửi đúng chỉ số đáp án và các trường', async () => {
  const mock = setup('lecturer', []);
  await screen.findByText('Chưa có câu luyện tập. Chọn “Thêm câu hỏi”.');
  fireEvent.click(screen.getByRole('button', { name: 'Thêm câu hỏi' }));
  fireEvent.change(screen.getByLabelText('Đề bài'), { target: { value: '1 + 1?' } });
  fireEvent.change(screen.getByLabelText('Phương án 1'), { target: { value: '1' } });
  fireEvent.change(screen.getByLabelText('Phương án 2'), { target: { value: '2' } });
  fireEvent.click(screen.getByRole('radio', { name: 'Đáp án đúng 2' }));
  fireEvent.change(screen.getByLabelText('Bài học (tùy chọn)'), { target: { value: 'l1' } });
  fireEvent.change(screen.getByLabelText('Giải thích'), { target: { value: result.explanation } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu câu hỏi' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method)!;
  expect(path).toBe('/api/classes/c1/practice');
  expect(JSON.parse(String(init?.body))).toEqual({ kind: 'mcq', stem: '1 + 1?', options: ['1', '2'], answer_key: '1', explanation: result.explanation, lesson_id: 'l1' });
  expect(new Headers(init?.headers).get('X-DUT-CSRF')).toBe('1');
});

it.each([true, false])('SV chỉ thấy kết quả và giải thích sau nộp: %s', async correct => {
  const mock = setup('student', [student], () => response({ ...result, is_correct: correct }));
  await screen.findByText('1 + 1?');
  expect(screen.queryByText('Đáp án đúng')).not.toBeInTheDocument();
  expect(screen.queryByText(result.explanation)).not.toBeInTheDocument();
  expect(screen.getByRole('group', { name: '1 + 1?' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  expect(await screen.findByText(correct ? 'Đúng' : 'Chưa đúng')).toBeInTheDocument();
  expect(screen.getByText(result.explanation)).toBeInTheDocument();
  expect(screen.getByText('Đã làm 1 lần')).toBeInTheDocument();
  expect(JSON.parse(String(mock.mock.calls.find(([, init]) => init?.method)?.[1]?.body)).response).toBe('1');
});

it('focus moves to the result after Nộp and back to the answer after Làm lại', async () => {
  setup('student', [student], () => response(result));
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  const submit = screen.getByRole('button', { name: 'Nộp' });
  submit.focus();
  fireEvent.click(submit);
  const box = await screen.findByRole('region', { name: 'Kết quả lượt làm' });
  await waitFor(() => expect(box).toHaveFocus());
  const again = screen.getByRole('button', { name: 'Làm lại' });
  again.focus();
  fireEvent.click(again);
  await waitFor(() => expect(screen.getAllByRole('radio')[0]).toHaveFocus());
});

it('a result that arrives after the student moved on does not take focus', async () => {
  let finish!: (value: Response) => void;
  setup('student', [student], () => new Promise<Response>(resolve => { finish = resolve; }));
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  const elsewhere = document.body.appendChild(document.createElement('button'));
  elsewhere.focus();
  await waitFor(() => expect(finish).toBeTypeOf('function'));
  finish(response(result));
  await screen.findByRole('region', { name: 'Kết quả lượt làm' });
  expect(elsewhere).toHaveFocus();
  elsewhere.remove();
});

it('lượt làm thành công làm mới tiến độ của lớp', async () => {
  const spy = vi.spyOn(QueryClient.prototype, 'invalidateQueries');
  setup('student', [student], () => response(result));
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  expect(spy).toHaveBeenCalledWith({ queryKey: ['progress', 'c1'] });
  spy.mockRestore();
});

it('lỗi mạng giữ nguyên payload và key; Làm lại tạo key mới', async () => {
  let first = true;
  const mock = setup('student', [student], () => { if (first) { first = false; throw new TypeError('Failed to fetch'); } return response(result); });
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Không thể kết nối máy chủ. Vui lòng thử lại.');
  expect(screen.getByRole('radio', { name: '2' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  const writes = () => mock.mock.calls.filter(([, init]) => init?.method).map(([, init]) => JSON.parse(String(init?.body)));
  expect(writes()[0]).toEqual(writes()[1]);
  fireEvent.click(screen.getByRole('button', { name: 'Làm lại' }));
  expect(screen.queryByText(result.explanation)).not.toBeInTheDocument();
  expect(screen.getByRole('radio', { name: '2' })).not.toBeChecked();
  fireEvent.click(screen.getByRole('radio', { name: '1' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đã làm 2 lần');
  expect(writes()[2].idempotency_key).not.toBe(writes()[0].idempotency_key);
});

it('lượt nộp chưa có kết quả giữ đáp án và key khi rời trang rồi quay lại', async () => {
  const before = setup('student', [student], () => { throw new TypeError('Failed to fetch'); });
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByRole('alert');
  const sent = JSON.parse(String(before.mock.calls.find(([, init]) => init?.method)?.[1]?.body));
  cleanup(); // Navigating away unmounts the card; the server may already have stored the attempt.
  const after = setup('student', [{ ...student, my_attempts: 1 }], () => response(result)); // A was stored.
  expect(await screen.findByRole('radio', { name: '2' })).toBeChecked();
  expect(screen.getByRole('radio', { name: '2' })).toBeDisabled();
  expect(screen.getByText(/Lần nộp trước chưa nhận được kết quả/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  expect(JSON.parse(String(after.mock.calls.find(([, init]) => init?.method)?.[1]?.body))).toEqual(sent);
  expect(Object.keys(sessionStorage).filter(key => key.includes(':practice:'))).toEqual([]);
  expect(screen.getByText('Đã làm 1 lần')).toBeInTheDocument(); // The replay is not a second attempt.
});

it('câu tự luận đang viết dở còn nguyên khi rời trang rồi quay lại, chưa tính lượt', async () => {
  const short = { ...student, kind: 'short' as const, options: null };
  setup('student', [short]);
  fireEvent.change(await screen.findByLabelText('Câu trả lời'), { target: { value: 'Con trỏ lưu địa chỉ' } });
  cleanup(); // Navigating away unmounts the card before anything was sent.
  const mock = setup('student', [short], () => response({ ...result, is_correct: null }));
  const field = await screen.findByLabelText('Câu trả lời');
  expect(field).toHaveValue('Con trỏ lưu địa chỉ');
  expect(field).toBeEnabled(); // Still editable: nothing was submitted.
  expect(screen.queryByText(/Lần nộp trước chưa nhận được kết quả/)).not.toBeInTheDocument();
  expect(screen.getByText('Đã làm 0 lần')).toBeInTheDocument();
  fireEvent.change(field, { target: { value: 'Con trỏ lưu địa chỉ ô nhớ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đã ghi nhận câu trả lời');
  expect(JSON.parse(String(mock.mock.calls.find(([, init]) => init?.method)?.[1]?.body)).response).toBe('Con trỏ lưu địa chỉ ô nhớ');
  expect(Object.keys(sessionStorage).filter(key => key.includes(':practice'))).toEqual([]);
});

it('Làm lại xóa câu trả lời đang viết đã lưu', async () => {
  sessionStorage.setItem('dutlearn:draft:u1:practice-answer:q1', '1');
  setup('student', [student], () => response(result));
  expect(await screen.findByRole('radio', { name: '2' })).toBeChecked();
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  fireEvent.click(screen.getByRole('button', { name: 'Làm lại' }));
  expect(screen.getByRole('radio', { name: '2' })).not.toBeChecked();
  expect(Object.keys(sessionStorage).filter(key => key.includes(':practice'))).toEqual([]);
});

it('lượt cũ thành công muộn không xóa key của lượt mới đang chờ', async () => {
  let finish!: (value: Response) => void;
  setup('student', [student], () => new Promise<Response>(resolve => { finish = resolve; }));
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await waitFor(() => expect(finish).toBeTypeOf('function'));
  cleanup();
  setup('student', [student], () => { throw new TypeError('Failed to fetch'); });
  fireEvent.click(await screen.findByRole('button', { name: 'Làm lại' }));
  fireEvent.click(screen.getByRole('radio', { name: '1' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByRole('alert');
  const pending = sessionStorage.getItem('dutlearn:draft:u1:practice:q1');
  expect(JSON.parse(pending ?? 'null')?.response).toBe('0');
  finish(response(result));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(sessionStorage.getItem('dutlearn:draft:u1:practice:q1')).toBe(pending);
});

it('Làm lại trên lượt khôi phục bỏ key cũ', async () => {
  sessionStorage.setItem('dutlearn:draft:u1:practice:q1', JSON.stringify({ response: '1', idempotency_key: 'old' }));
  const mock = setup('student', [student], () => response(result));
  fireEvent.click(await screen.findByRole('button', { name: 'Làm lại' }));
  expect(sessionStorage.getItem('dutlearn:draft:u1:practice:q1')).toBeNull();
  fireEvent.click(screen.getByRole('radio', { name: '2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  const body = JSON.parse(String(mock.mock.calls.find(([, init]) => init?.method)?.[1]?.body));
  expect(body.response).toBe('1');
  expect(body.idempotency_key).not.toBe('old');
});

it('chỉ AI nháp có Duyệt, AI nháp không được Công bố', async () => {
  const mock = setup('lecturer', [lecturer, { ...lecturer, id: 'ai', stem: 'AI question', origin: 'ai' }]);
  const ai = (await screen.findByText('AI question')).closest('article')!;
  const human = screen.getByText('1 + 1?').closest('article')!;
  expect(within(human).queryByRole('button', { name: 'Duyệt' })).not.toBeInTheDocument();
  expect(within(ai).queryByRole('button', { name: 'Công bố' })).not.toBeInTheDocument();
  fireEvent.click(within(ai).getByRole('button', { name: 'Duyệt' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/practice/ai/approve', expect.objectContaining({ method: 'POST' })));
});

it('sửa câu đang dùng cảnh báo phiên bản và ngừng dùng cần xác nhận', async () => {
  const mock = setup('lecturer', [{ ...lecturer, status: 'published' }]);
  fireEvent.click(await screen.findByRole('button', { name: 'Sửa' }));
  expect(screen.getByRole('dialog')).toHaveTextContent('Câu đang dùng sẽ được thay bằng phiên bản mới; các lần làm cũ giữ nguyên đề cũ.');
  fireEvent.click(screen.getByRole('button', { name: 'Hủy' }));
  fireEvent.click(screen.getByRole('button', { name: 'Ngừng dùng' }));
  expect(mock.mock.calls.filter(([, init]) => init?.method)).toHaveLength(0);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Hủy' })).toHaveFocus());
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/practice/q1/retire', expect.objectContaining({ method: 'POST' })));
});

it('tự luận hiển thị đáp án mẫu và ghi chú không chấm tự động', async () => {
  setup('student', [{ ...student, kind: 'short', options: null }], () => response({ ...result, is_correct: null, answer_key: 'Đáp án mẫu của GV' }));
  fireEvent.change(await screen.findByLabelText('Câu trả lời'), { target: { value: 'Trả lời' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đã ghi nhận câu trả lời');
  expect(screen.getByText('Đáp án mẫu của GV')).toBeInTheDocument();
  expect(screen.getByText('Câu tự luận không chấm tự động; hãy tự đối chiếu với đáp án mẫu.')).toBeInTheDocument();
});

it.each([500, 200])('keeps generation result outside the dialog after Escape: %s', async status => {
  let finish!: (value: Response) => void;
  setupGeneration(() => new Promise<Response>(resolve => { finish = resolve; }));
  await screen.findByRole('option', { name: 'Học liệu một' });
  fireEvent.click(screen.getByRole('button', { name: 'Tạo câu nháp' }));
  await screen.findByText('Đang soạn câu hỏi… có thể mất đến một phút');
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape', code: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(screen.getByText('Đang soạn câu hỏi… có thể mất đến một phút')).toBeInTheDocument();
  finish(response(status === 200 ? { created: [], requested: 3, skipped: 3 } : { error: { code: 'request_failed', message: 'Không thể tạo câu hỏi.' } }, status));
  const message = status === 200 ? 'AI chưa tạo được câu hợp lệ từ khoảng trang này. Hãy thử khoảng trang khác.' : 'Không thể tạo câu hỏi.';
  expect(await screen.findByRole('alert')).toHaveTextContent(message);
  fireEvent.click(screen.getByRole('button', { name: 'Mở lại đề xuất câu hỏi' }));
  expect(screen.getByRole('alert')).toHaveTextContent(message);
});

it.each(['source_changed', 'invalid_transition'])('refreshes source warnings after a rejected transition: %s', async code => {
  const source = { material_id: 'm1', material_title: 'Học liệu một', version_id: 'v1', page_index: 0, page_label: '1', is_current: true };
  const items = [{ ...lecturer, origin: 'ai' as const, source }];
  const mock = setup('lecturer', items, () => {
    items[0] = { ...items[0], source: { ...source, is_current: false } };
    return response({ error: { code, message: 'Nguồn đã thay đổi.' } }, 409);
  });
  fireEvent.click(await screen.findByRole('button', { name: 'Duyệt' }));
  expect(await screen.findByText('Nguồn đã thay đổi')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Duyệt' })).toBeDisabled();
  expect(mock.mock.calls.filter(([path, init]) => path.includes('/practice?') && !init?.method).length).toBeGreaterThan(1);
});

it('bớt phương án đang là đáp án đúng thì bắt chọn lại, không tự gán', async () => {
  const mock = setup('lecturer', []);
  await screen.findByText('Chưa có câu luyện tập. Chọn “Thêm câu hỏi”.');
  fireEvent.click(screen.getByRole('button', { name: 'Thêm câu hỏi' }));
  fireEvent.change(screen.getByLabelText('Đề bài'), { target: { value: 'Chọn số chẵn' } });
  fireEvent.click(screen.getByRole('button', { name: 'Thêm phương án' }));
  ['1', '2', '3'].forEach((v, i) => fireEvent.change(screen.getByLabelText(`Phương án ${i + 1}`), { target: { value: v } }));
  fireEvent.click(screen.getByRole('radio', { name: 'Đáp án đúng 2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Bớt phương án 2' }));
  expect(screen.getAllByRole('radio').every(r => !(r as HTMLInputElement).checked)).toBe(true);
  expect(screen.getByText('Chọn lại đáp án đúng trước khi lưu.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Lưu câu hỏi' })).toBeDisabled();
  fireEvent.click(screen.getByRole('radio', { name: 'Đáp án đúng 2' }));
  fireEvent.click(screen.getByRole('button', { name: 'Lưu câu hỏi' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [, init] = mock.mock.calls.find(([, init]) => init?.method)!;
  expect(JSON.parse(String(init?.body))).toMatchObject({ options: ['1', '3'], answer_key: '1' });
});

it('bớt phương án đứng trước đáp án đúng thì dời chỉ số', async () => {
  const mock = setup('lecturer', []);
  await screen.findByText('Chưa có câu luyện tập. Chọn “Thêm câu hỏi”.');
  fireEvent.click(screen.getByRole('button', { name: 'Thêm câu hỏi' }));
  fireEvent.change(screen.getByLabelText('Đề bài'), { target: { value: 'Chọn 3' } });
  fireEvent.click(screen.getByRole('button', { name: 'Thêm phương án' }));
  ['1', '2', '3'].forEach((v, i) => fireEvent.change(screen.getByLabelText(`Phương án ${i + 1}`), { target: { value: v } }));
  fireEvent.click(screen.getByRole('radio', { name: 'Đáp án đúng 3' }));
  fireEvent.click(screen.getByRole('button', { name: 'Bớt phương án 1' }));
  expect(screen.getByRole('radio', { name: 'Đáp án đúng 2' })).toBeChecked();
  fireEvent.click(screen.getByRole('button', { name: 'Lưu câu hỏi' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [, init] = mock.mock.calls.find(([, init]) => init?.method)!;
  expect(JSON.parse(String(init?.body))).toMatchObject({ options: ['2', '3'], answer_key: '1' });
});

it.each([[503, true], [403, false]] as const)('nạp lại lỗi %s: giữ câu đang sửa = %s', async (status, kept) => {
  const mock = setup('lecturer', [lecturer]);
  fireEvent.click(await screen.findByRole('button', { name: 'Sửa' }));
  fireEvent.change(screen.getByLabelText('Đề bài'), { target: { value: 'Đề đang sửa dài' } });
  mock.mockImplementation(async () => response({ error: { code: 'unavailable', message: 'Máy chủ bận.' } }, status));
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await waitFor(() => expect(mock.mock.calls.length).toBeGreaterThan(1));
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Thử lại', hidden: true }).length).toBeGreaterThan(0));
  if (kept) expect(screen.getByLabelText('Đề bài')).toHaveValue('Đề đang sửa dài');
  else expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  focusManager.setFocused(undefined);
});

it('mất quyền rồi lỗi máy chủ vẫn ẩn danh sách cũ', async () => {
  const mock = setup('lecturer', [lecturer]);
  const mounted = mock;
  await screen.findByRole('button', { name: 'Sửa' });
  const refetchWith = async (status: number) => {
    const before = mock.mock.calls.length;
    mock.mockImplementation(async () => response({ error: { code: 'x', message: 'Lỗi.' } }, status));
    act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
    await waitFor(() => expect(mock.mock.calls.length).toBeGreaterThan(before));
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Thử lại' }).length).toBeGreaterThan(0));
  };
  await refetchWith(403);
  expect(screen.queryByRole('button', { name: 'Sửa' })).not.toBeInTheDocument();
  await refetchWith(503);
  await new Promise(resolve => setTimeout(resolve, 20));
  expect(screen.queryByRole('button', { name: 'Sửa' })).not.toBeInTheDocument();
  focusManager.setFocused(undefined);
  // Leaving and coming back with the same cache still hides the rows.
  const { client } = mounted;
  cleanup();
  render(<QueryClientProvider client={client}><MemoryRouter><LecturerPractice classId="c1" userId="u1" lessons={[]} /></MemoryRouter></QueryClientProvider>);
  await new Promise(resolve => setTimeout(resolve, 20));
  expect(screen.queryByRole('button', { name: 'Sửa' })).not.toBeInTheDocument();
});

it.each([[503, true], [403, false]] as const)('SV: nạp lại lỗi %s giữ đáp án đang chọn = %s', async (status, kept) => {
  const mock = setup('student', [student]);
  fireEvent.click(await screen.findByRole('radio', { name: '2' }));
  mock.mockImplementation(async () => response({ error: { code: 'x', message: 'Lỗi.' } }, status));
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await waitFor(() => expect(mock.mock.calls.length).toBeGreaterThan(1));
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Thử lại' }).length).toBeGreaterThan(0));
  if (kept) expect(screen.getByRole('radio', { name: '2' })).toBeChecked();
  else expect(screen.queryByRole('radio', { name: '2' })).not.toBeInTheDocument();
  focusManager.setFocused(undefined);
});
it('sau khi làm câu AI, sinh viên mở được đoạn nguồn (cùng tab, đúng trang và đoạn); không có nguồn thì không hiện link', async () => {
  const source = { version_id: 'v1', material_title: 'Giáo trình C', page_index: 11, page_label: '12', char_start: 40, char_end: 90 };
  setup('student', [student], () => response({ ...result, source }));
  fireEvent.click(await screen.findByRole('radio', { name: /2$/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  const link = await screen.findByRole('link', { name: 'Xem đoạn nguồn: Giáo trình C, trang 12' });
  expect(link).toHaveAttribute('href', '/doc/v1?page=12&hl=40-90');
  expect(link).not.toHaveAttribute('target');
  cleanup();
  setup('student', [student], () => response({ ...result, source: null }));
  fireEvent.click(await screen.findByRole('radio', { name: /2$/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Nộp' }));
  await screen.findByText('Đúng');
  expect(screen.queryByRole('link', { name: /Xem đoạn nguồn/ })).not.toBeInTheDocument();
});

it('a practised question shows how the latest attempt went, updated by a new attempt', async () => {
  setup('student', [{ ...student, my_attempts: 2, my_last_correct: false }, { ...student, id: 'q2', kind: 'short', stem: 'Giải thích', options: null, my_attempts: 1, my_last_correct: null }], () => response({ ...result, is_correct: true }));
  const card = (await screen.findByRole('group', { name: '1 + 1?' })).closest('article')!;
  expect(within(card).getByText('Lần gần nhất: Chưa đúng')).toHaveClass('pill-bad');
  expect(screen.getAllByText(/^Lần gần nhất/)).toHaveLength(1); // a short answer has no automatic outcome
  fireEvent.click(within(card).getByRole('radio', { name: '2' }));
  fireEvent.click(within(card).getByRole('button', { name: 'Nộp' }));
  expect(await within(card).findByText('Đúng')).toBeInTheDocument();
  expect(within(card).queryByText(/^Lần gần nhất/)).not.toBeInTheDocument(); // the result itself says it
  fireEvent.click(within(card).getByRole('button', { name: 'Làm lại' }));
  expect(within(card).getByText('Lần gần nhất: Đúng')).toHaveClass('pill-ok');
});
