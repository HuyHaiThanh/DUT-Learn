import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { LecturerPractice, StudentPractice } from './Practice';
import { pickQuestions } from './Session';
import type { StudentQuestion } from './types';

const q = (id: string, extra: Partial<StudentQuestion> = {}): StudentQuestion => ({ id, kind: 'mcq', stem: `Câu ${id}?`, options: ['A1', 'B1', 'C1'], lesson_id: null, my_attempts: 0, my_last_correct: null, ...extra });
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const past = new Date(Date.now() - 3600_000).toISOString();

function renderStudent(items: StudentQuestion[], write: (path: string, init: RequestInit) => Response) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => init.method ? write(path, init) : response(items));
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const view = render(<QueryClientProvider client={client}><MemoryRouter><StudentPractice classId="c1" userId="u1" lessons={[{ id: 'l1', title: 'Chương 1', position: 0, is_published: true }]} /></MemoryRouter></QueryClientProvider>);
  return { mock, view, client };
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); sessionStorage.clear(); });

it('chọn câu chưa làm trước, rồi câu sai, rồi câu còn lại', () => {
  const items = [q('done', { my_attempts: 1, my_last_correct: true }), q('wrong', { my_attempts: 2, my_last_correct: false }), q('new')];
  expect(pickQuestions(items, 2)).toEqual(['new', 'wrong']);
});

it('lọc theo chương và trạng thái; đếm câu cần ôn', async () => {
  renderStudent([q('a', { lesson_id: 'l1' }), q('b', { my_attempts: 1, my_last_correct: false, review_due_at: past }), q('c', { my_attempts: 1, my_last_correct: true })], () => response({}));
  expect(await screen.findByRole('button', { name: 'Ôn câu sai (1)' })).toBeEnabled();
  fireEvent.click(screen.getByRole('button', { name: /^Chưa làm/ }));
  expect(screen.getByText('Câu a?')).toBeInTheDocument();
  expect(screen.queryByText('Câu c?')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: /^Tất cả \(/ }));
  fireEvent.change(screen.getByLabelText('Chương'), { target: { value: 'l1' } });
  expect(screen.queryByText('Câu b?')).toBeNull();
  expect(screen.getByRole('button', { name: 'Bắt đầu phiên (1 câu)' })).toBeEnabled();
});

it('phiên: phím số chọn, Enter kiểm tra, bỏ qua, kết quả và ôn lại câu sai', async () => {
  const keys: string[] = [];
  const { mock } = renderStudent([q('x'), q('y')], (path, init) => {
    const body = JSON.parse(String(init.body)) as { response: string; idempotency_key: string };
    keys.push(body.idempotency_key);
    return response({ attempt_id: 'a', is_correct: body.response === '1', answer_key: '1', explanation: 'Vì B1.', submitted_at: past, source: { version_id: 'v1', material_title: 'Giáo trình', page_index: 2, page_label: null, char_start: 1, char_end: 9 } });
  });
  fireEvent.click(await screen.findByRole('button', { name: 'Bắt đầu phiên (2 câu)' }));
  const step = await screen.findByRole('article', { name: 'Câu 1 trên 2' });
  fireEvent.keyDown(step, { key: '3' });
  expect(within(step).getAllByRole('radio')[2]).toBeChecked();
  fireEvent.keyDown(step, { key: 'Enter' });
  expect(await screen.findByText('Chưa đúng')).toBeInTheDocument();
  expect(screen.getByText('Vì B1.')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Xem lại trong học liệu' })).toHaveAttribute('href', '/doc/v1?page=3&hl=1-9');
  expect(screen.getByRole('list', { name: 'Tiến độ phiên' }).children[0]).toHaveAttribute('aria-label', 'Câu 1: sai');
  // the session survives a reload of the page
  expect(JSON.parse(sessionStorage.getItem('dutlearn:draft:u1:practice-session:c1') ?? '{}').outcomes.x.status).toBe('done');
  fireEvent.click(screen.getByRole('button', { name: 'Câu tiếp' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Bỏ qua' }));
  expect(await screen.findByRole('heading', { name: 'Đúng 0/1 câu' })).toBeInTheDocument();
  expect(screen.getByText('Bỏ qua 1 câu.')).toBeInTheDocument();
  expect(mock.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === 'POST')).toHaveLength(1);
  fireEvent.click(screen.getByRole('button', { name: 'Ôn lại các câu sai' }));
  expect(await screen.findByRole('article', { name: 'Câu 1 trên 1' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Kết thúc phiên' }));
  expect(sessionStorage.getItem('dutlearn:draft:u1:practice-session:c1')).toBeNull();
  expect(keys).toHaveLength(1);
});

it('gửi lại sau lỗi mạng dùng cùng khóa chống trùng', async () => {
  const keys: string[] = [];
  let fail = true;
  renderStudent([q('x')], (_path, init) => {
    keys.push((JSON.parse(String(init.body)) as { idempotency_key: string }).idempotency_key);
    if (fail) { fail = false; throw new TypeError('network'); }
    return response({ attempt_id: 'a', is_correct: true, answer_key: '1', explanation: '', submitted_at: past });
  });
  fireEvent.click(await screen.findByRole('button', { name: /Bắt đầu phiên/ }));
  fireEvent.click(screen.getAllByRole('radio')[1]);
  fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra' }));
  expect(await screen.findByText('Đúng')).toBeInTheDocument();
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
});

it('báo câu hỏi lỗi sau khi kiểm tra', async () => {
  const { mock } = renderStudent([q('x')], path => path.endsWith('/reports') ? response({ id: 'r1' }, 201) : response({ attempt_id: 'a', is_correct: true, answer_key: '0', explanation: '', submitted_at: past }));
  fireEvent.click(await screen.findByRole('button', { name: /Bắt đầu phiên/ }));
  fireEvent.click(screen.getAllByRole('radio')[0]);
  fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Báo câu hỏi lỗi' }));
  const dialog = await screen.findByRole('dialog');
  fireEvent.change(within(dialog).getByLabelText('Lý do'), { target: { value: 'unclear' } });
  fireEvent.change(within(dialog).getByLabelText('Ghi chú (tùy chọn)'), { target: { value: 'Đề thiếu dữ kiện' } });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Gửi báo lỗi' }));
  expect(await screen.findByText('Đã gửi báo lỗi. Giảng viên sẽ xem lại câu này.')).toBeInTheDocument();
  const call = mock.mock.calls.find(([path]) => String(path).endsWith('/practice/x/reports'));
  expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ reason: 'unclear', note: 'Đề thiếu dữ kiện' });
});

it('giảng viên thấy báo lỗi và đánh dấu đã xử lý', async () => {
  let resolved = false;
  const report = { id: 'r1', question_id: 'q1', stem: 'Câu bị báo?', reason: 'wrong_key', note: 'Sai đáp án', student_name: 'Thảo', created_at: past, resolved_at: null };
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => {
    if (init.method) { resolved = true; return response({ ...report, resolved_at: past }); }
    if (path.endsWith('/reports')) return response(resolved ? [] : [report]);
    return response([]);
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><LecturerPractice classId="c1" userId="u1" lessons={[]} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText('Báo lỗi từ sinh viên (1)')).toBeInTheDocument();
  expect(screen.getByText('“Sai đáp án”')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Đánh dấu đã xử lý' }));
  await waitFor(() => expect(screen.getByText('Báo lỗi từ sinh viên (0)')).toBeInTheDocument());
  expect(mock).toHaveBeenCalledWith(expect.stringContaining('/practice-reports/r1/resolve'), expect.objectContaining({ method: 'POST' }));
});
