import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { Assignments } from '@/pages/class/Assignments';
import type { ClassOutletContext } from '@/pages/class/ClassLayout';
import { apiFetch } from '@/api/client';
import { reconcileAssignmentRole } from './cache';
import { date, deadlineLabel, isUrgent, localDate, type Assignment, type Grade, type Version } from './shared';

const item: Assignment = { id: 'a1', title: 'Con trỏ', instructions: 'Viết chương trình', criteria: 'Đúng kết quả', due_at: null, lesson_id: null, status: 'published', submission_count: 1, my_versions: 0, my_grade_published: false };
const version: Version = { id: 'v1', version_id: 'v1', version_no: 1, content: 'int main() {\n  return 0;\n}', submitted_at: '2026-11-12T16:59:00Z', is_late: false, grade: null };
const grade: Grade = { revision_id: 'g1', revision_no: 1, status: 'draft', grade: 8.25, comment: 'Nhận xét nháp', criteria_snapshot: 'Đúng kết quả', published_at: null };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function setup({ role = 'student', detail = true, assignment = item, assignments, roster, versions = [] as Version[], rosterVersions = [version], revisions = () => [grade], write = async () => response({}) }:
  { role?: 'student' | 'lecturer'; detail?: boolean; assignment?: Assignment; assignments?: Assignment[]; roster?: unknown[]; versions?: Version[]; rosterVersions?: Version[]; revisions?: () => Grade[]; write?: (path: string, init: RequestInit) => Promise<Response> } = {}) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => {
    if (init?.method) return write(path, init);
    if (path === '/api/classes/c1/assignments') return response(assignments ?? [assignment]);
    if (path === '/api/assignments/a1') return response({ class_id: 'c1', ...assignment });
    if (path === '/api/assignments/a1/submissions/me') return response(versions);
    if (path === '/api/assignments/a1/submissions') return response(roster ?? [{ student: { id: 's1', full_name: 'Nguyễn An', email: 'an@example.test' }, versions: rosterVersions, latest_grade: grade }]);
    if (path === '/api/submission-versions/v1') return response({ ...version, revisions: revisions() });
    if (path === '/api/submission-versions/v2') return response({ ...version, id: 'v2', version_id: 'v2', version_no: 2, revisions: [] });
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', mock);
  const classroom: ClassOutletContext['classroom'] = { id: 'c1', course_id: 'course1', code: 'L1', course_code: 'CS1', course_name: 'Lập trình', term: '2026.1', content_version: 0, status: 'open', role, lessons: [{ id: 'l1', title: 'Con trỏ', position: 0, is_published: true }] };
  const context = { classroom, me: { id: 'u1', full_name: 'Test', email: 'test@example.test', system_role: 'user', classes: [] } } satisfies ClassOutletContext;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/lop/c1/bai-tap${detail ? '/a1' : ''}`]}><Routes><Route path="/lop/:classId" element={<Outlet context={context} />}><Route path="bai-tap/*" element={<Assignments />} /></Route></Routes></MemoryRouter></QueryClientProvider>);
  return Object.assign(mock, { client });
}
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); localStorage.clear(); });

it.each([204, 409])('xóa bài tập nháp chưa có bài nộp qua xác nhận, kết quả %s', async status => {
  const mock = setup({ role: 'lecturer', detail: false, assignment: { ...item, status: 'draft', submission_count: 0 }, write: async () => status === 204 ? new Response(null, { status }) : response({ error: { code: 'assignment_in_use', message: 'Bài tập đã có bài nộp.' } }, status) });
  fireEvent.click(await screen.findByRole('button', { name: `Xóa bài nháp: ${item.title}` }));
  expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  if (status === 409) expect(await screen.findByRole('alert')).toHaveTextContent('Bài tập đã có bài nộp.');
  else await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(mock.mock.calls.find(([, init]) => init?.method === 'DELETE')?.[0]).toBe('/api/assignments/a1');
});

it.each([{ status: 'published', submission_count: 0 }, { status: 'draft', submission_count: 1 }] as const)('ẩn xóa bài tập khi không đủ điều kiện: %j', async changes => {
  setup({ role: 'lecturer', detail: false, assignment: { ...item, ...changes } });
  await screen.findByRole('link', { name: item.title });
  expect(screen.queryByRole('button', { name: `Xóa bài nháp: ${item.title}` })).not.toBeInTheDocument();
});

it('shows one criteria heading and puts draft/publish actions together without nesting the confirmation form', async () => {
  setup({ role: 'lecturer' });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  await screen.findByLabelText('Điểm');
  expect(screen.getAllByRole('heading', { name: 'Tiêu chí chấm' })).toHaveLength(1);
  const save = screen.getByRole<HTMLButtonElement>('button', { name: 'Lưu nháp' });
  const publish = screen.getByRole('button', { name: 'Công bố điểm' });
  expect(save.parentElement).toBe(publish.parentElement);
  expect(save.form).toBe(screen.getByLabelText('Điểm').closest('form'));
  expect(publish.closest('form')).toBeNull();
  expect(screen.getByLabelText('Phiên bản bài nộp')).toBeInTheDocument();
});

it('enables publishing after saving 8.50 as numeric 8.5', async () => {
  let saved = grade;
  setup({ role: 'lecturer', revisions: () => [saved], write: async () => {
    saved = { ...grade, grade: 8.5 };
    return response(saved);
  } });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Điểm'), { target: { value: '8.50' } });
  expect(screen.getByRole('button', { name: 'Công bố điểm' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await screen.findByText('Đã lưu nháp.');
  await waitFor(() => expect(screen.getByRole('button', { name: 'Công bố điểm' })).toBeEnabled());
  fireEvent.change(screen.getByLabelText('Điểm'), { target: { value: '' } });
  expect(screen.getByRole('button', { name: 'Công bố điểm' })).toBeDisabled();
});

it('creates an assignment with the exact body and Vietnam due date', async () => {
  const mock = setup({ role: 'lecturer', detail: false });
  fireEvent.click(screen.getByRole('button', { name: 'Tạo bài tập' }));
  const dialog = screen.getByRole('dialog');
  fireEvent.change(within(dialog).getByLabelText('Tiêu đề'), { target: { value: 'Bài mới' } });
  fireEvent.change(within(dialog).getByLabelText('Hướng dẫn'), { target: { value: 'Làm bài' } });
  fireEvent.change(within(dialog).getByLabelText('Tiêu chí chấm'), { target: { value: 'Đúng' } });
  fireEvent.change(within(dialog).getByLabelText('Hạn nộp'), { target: { value: '2026-11-12T23:59' } });
  fireEvent.change(within(dialog).getByLabelText('Bài học'), { target: { value: 'l1' } });
  fireEvent.submit(within(dialog).getByRole('form', { name: 'Tạo bài tập' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method === 'POST')!;
  expect(path).toBe('/api/classes/c1/assignments');
  expect(JSON.parse(String(init?.body))).toEqual({ title: 'Bài mới', instructions: 'Làm bài', criteria: 'Đúng', due_at: '2026-11-12T16:59:00.000Z', lesson_id: 'l1' });
  expect(new Headers(init?.headers).get('X-DUT-CSRF')).toBe('1');
});

it('keeps the payload and key after network failure, changes key on editing', async () => {
  const mock = setup({ write: async () => { throw new TypeError('Failed to fetch'); } });
  const input = await screen.findByLabelText('Bài làm');
  fireEvent.change(input, { target: { value: 'Answer' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await waitFor(() => expect(mock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(2));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Nộp bài' })).toBeEnabled());
  fireEvent.change(input, { target: { value: 'Changed' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await waitFor(() => expect(mock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(3));
  const bodies = mock.mock.calls.filter(([, init]) => init?.method === 'POST').map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies[0]).toEqual(bodies[1]);
  expect(bodies[0].idempotency_key).toMatch(/^[0-9a-f-]{36}$/);
  expect(bodies[2].idempotency_key).not.toBe(bodies[0].idempotency_key);
  expect(bodies[2].content).toBe('Changed');
});

it('shows only published feedback for each student version', async () => {
  const write = vi.fn(async () => response({}));
  setup({ write, versions: [version, { ...version, id: 'v2', version_id: 'v2', version_no: 2, grade: { revision_id: 'r2', grade: 9.5, comment: 'Đã công bố nhận xét', published_at: '2026-11-13T00:00:00Z' } }] });
  expect(await screen.findByText('Điểm: 9,5/10')).toBeInTheDocument();
  await waitFor(() => expect(write).toHaveBeenCalledWith('/api/events', expect.objectContaining({ body: JSON.stringify({ class_id: 'c1', type: 'feedback_viewed', ref_id: 'r2' }) })));
  expect(screen.getByText('Đã công bố nhận xét')).toBeInTheDocument();
  expect(screen.queryByText('Nhận xét nháp')).not.toBeInTheDocument();
  expect(screen.getAllByText('23:59, 12/11/2026')).toHaveLength(2);
  expect(screen.getByRole('button', { name: 'Nộp lại' })).toBeInTheDocument();
});

it('requires confirmation before publishing a grade and allows cancellation', async () => {
  const mock = setup({ role: 'lecturer' });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Công bố điểm' }));
  let dialog = screen.getByRole('dialog');
  expect(dialog).toHaveTextContent('Sinh viên sẽ thấy điểm và nhận xét này. Sau khi công bố, muốn sửa phải tạo bản chấm mới.');
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  fireEvent.click(within(dialog).getByRole('button', { name: 'Hủy' }));
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Công bố điểm' }));
  dialog = screen.getByRole('dialog');
  fireEvent.click(within(dialog).getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(mock.mock.calls.some(([path, init]) => path === '/api/grade-revisions/g1/publish' && init?.method === 'POST')).toBe(true));
  // The server compares these with the saved draft, so a stale view cannot publish another grade.
  const [, init] = mock.mock.calls.find(([path]) => path === '/api/grade-revisions/g1/publish')!;
  expect(JSON.parse(String(init?.body))).toEqual({ grade: 8.25, comment: 'Nhận xét nháp' });
});

it('hides submission controls when closed', async () => {
  setup({ assignment: { ...item, status: 'closed' } });
  expect(await screen.findByText('Bài tập đã đóng nộp.')).toBeInTheDocument();
  expect(screen.queryByLabelText('Bài làm')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Nộp bài|Nộp lại/ })).not.toBeInTheDocument();
});

it('formats date and editor values in Asia/Ho_Chi_Minh', () => {
  expect(date('2026-11-12T16:59:00Z')).toBe('23:59, 12/11/2026');
  expect(localDate('2026-11-12T16:59:00Z')).toBe('2026-11-12T23:59');
});

it.each(['8,5', '8.5'])('sends decimal input %s as a number and displays Vietnamese scores', async input => {
  const mock = setup({ role: 'lecturer' });
  expect(await screen.findByText('Nháp: 8,25/10')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Điểm'), { target: { value: input } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/submission-versions/v1/grades', expect.objectContaining({ body: JSON.stringify({ grade: 8.5, comment: grade.comment }) })));
});

it('renders fenced student submission code without fence markers', async () => {
  setup({ versions: [{ ...version, content: 'Lời giải\n```c\nint *p = &a;\n```\nKết thúc' }] });
  await screen.findByText('Lời giải');
  expect(document.querySelector('.submission-content pre code')).toHaveTextContent('int *p = &a;');
  expect(document.querySelector('.submission-content')).not.toHaveTextContent('```');
  expect(screen.getByText('Kết thúc')).toBeInTheDocument();
});

it('renders fenced submission code in lecturer grading', async () => {
  setup({ role: 'lecturer', write: async () => response({}) });
  // The test API returns the selected submission through the same authorized endpoint.
  const original = globalThis.fetch;
  vi.stubGlobal('fetch', vi.fn(async (path: RequestInfo | URL, init?: RequestInit) => String(path) === '/api/submission-versions/v1'
    ? response({ ...version, content: '```c\nreturn 0;\n```', revisions: [grade] }) : original(path, init)));
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  await screen.findByLabelText('Điểm');
  expect(document.querySelector('.assignment-grading pre code')).toHaveTextContent('return 0;');
  expect(document.querySelector('.assignment-grading pre')).not.toHaveTextContent('```');
});

it('assignment status pills include an icon and visible words', async () => {
  setup({ detail: false, assignment: { ...item, due_at: '2099-11-30T16:59:00Z', my_grade_published: true } });
  const open = await screen.findByText('Đang mở nộp');
  expect(open.closest('.status-pill')?.querySelector('svg')).not.toBeNull();
  expect(screen.getByText('Chưa nộp').closest('.status-pill')).toBeInTheDocument();
  expect(screen.getByText('Đã chấm').closest('.status-pill')).toBeInTheDocument();
  expect(screen.getByText('Hạn nộp: 23:59, 30/11/2099')).toBeInTheDocument();
});


it.each(['student', 'lecturer'] as const)('rejects an assignment from another class for %s', async role => {
  const mock = setup({ role, assignment: { ...item, class_id: 'c2' } as Assignment });
  expect(await screen.findByRole('alert')).toHaveTextContent('Không tìm thấy bài tập.');
  expect(screen.queryByText(item.title)).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Bài làm')).not.toBeInTheDocument();
  expect(mock.mock.calls.some(([path]) => path.includes('/submissions'))).toBe(false);
});

it('restores a student draft and clears it after successful submission', async () => {
  localStorage.setItem('dutlearn:draft:u1:a1', JSON.stringify({ content: 'Bài đang viết', key: 'k-saved' }));
  const mock = setup({ write: async () => response({ version_id: 'v2' }, 201) });
  expect(await screen.findByLabelText('Bài làm')).toHaveValue('Bài đang viết');
  expect(screen.getByText('Đã khôi phục bài đang soạn.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await screen.findByText('Đã nộp bài.');
  const body = JSON.parse(String(mock.mock.calls.find(([, init]) => init?.method === 'POST')?.[1]?.body));
  expect(body).toEqual({ content: 'Bài đang viết', idempotency_key: 'k-saved' });
  expect(localStorage.getItem('dutlearn:draft:u1:a1')).toBeNull();
});

it('sends picked files as multipart and clears the draft afterwards (UX6)', async () => {
  const mock = setup({ write: async () => response({ version_id: 'v2', files: [] }, 201) });
  fireEvent.change(await screen.findByLabelText('Bài làm'), { target: { value: 'Có tệp' } });
  const input = document.querySelector<HTMLInputElement>('.file-picker input[type=file]')!;
  fireEvent.change(input, { target: { files: [new File(['int main(){}'], 'main.cpp')] } });
  expect(screen.getByText('main.cpp')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await screen.findByText('Đã nộp bài.');
  const body = mock.mock.calls.find(([, init]) => init?.method === 'POST')?.[1]?.body;
  expect(body).toBeInstanceOf(FormData);
  const form = body as FormData;
  expect(form.get('content')).toBe('Có tệp');
  expect((form.get('files') as File).name).toBe('main.cpp');
  expect(JSON.parse(localStorage.getItem('dutlearn:draft:u1:a1') ?? 'null')).toBeNull();
});

it('a late success of an earlier submission keeps the newer draft', async () => {
  let finish!: (value: Response) => void;
  setup({ write: () => new Promise<Response>(resolve => { finish = resolve; }) });
  fireEvent.change(await screen.findByLabelText('Bài làm'), { target: { value: 'Bản A' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await waitFor(() => expect(finish).toBeTypeOf('function'));
  cleanup(); // The student leaves while A is in flight, comes back and writes B.
  setup();
  fireEvent.change(await screen.findByLabelText('Bài làm'), { target: { value: 'Bản B' } });
  finish(response({ version_id: 'v2' }, 201));
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(JSON.parse(localStorage.getItem('dutlearn:draft:u1:a1') ?? 'null')?.content).toBe('Bản B');
  expect(screen.getByLabelText('Bài làm')).toHaveValue('Bản B');
});

it('reloads the assignment when the server says it closed, keeping the draft', async () => {
  const live = { ...item };
  setup({ assignment: live, write: async () => { live.status = 'closed'; return response({ error: { code: 'assignment_closed', message: 'Bài tập đã đóng nộp.' } }, 409); } });
  fireEvent.change(await screen.findByLabelText('Bài làm'), { target: { value: 'Bài làm muộn' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  expect(await screen.findByText('Bài tập đã đóng nộp.', { selector: '.state-panel' })).toBeInTheDocument();
  expect(screen.queryByLabelText('Bài làm')).not.toBeInTheDocument();
  expect(JSON.parse(localStorage.getItem('dutlearn:draft:u1:a1') ?? 'null')?.content).toBe('Bài làm muộn');
});

it('keeps the student draft across remounts and warns before unloading only while it exists', async () => {
  sessionStorage.clear();
  setup();
  const input = await screen.findByLabelText('Bài làm');
  fireEvent.change(input, { target: { value: 'Đang soạn' } });
  expect(JSON.parse(localStorage.getItem('dutlearn:draft:u1:a1')!).content).toBe('Đang soạn');
  const dirtyEvent = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(dirtyEvent);
  expect(dirtyEvent.defaultPrevented).toBe(true);
  cleanup();
  setup();
  expect(await screen.findByLabelText('Bài làm')).toHaveValue('Đang soạn');
  fireEvent.change(screen.getByLabelText('Bài làm'), { target: { value: '' } });
  expect(localStorage.getItem('dutlearn:draft:u1:a1')).toBeNull();
  const cleanEvent = new Event('beforeunload', { cancelable: true });
  window.dispatchEvent(cleanEvent);
  expect(cleanEvent.defaultPrevented).toBe(false);
});

it('does not render draft assignments to students in the list or the detail', async () => {
  const drafted = { ...item, status: 'draft' as const };
  setup({ assignment: drafted });
  expect(await screen.findByText('Không tìm thấy bài tập.')).toBeInTheDocument();
  expect(screen.queryByLabelText('Bài làm')).not.toBeInTheDocument();
  cleanup();
  setup({ assignment: drafted, detail: false });
  await waitFor(() => expect(screen.queryByRole('status')).not.toBeInTheDocument());
  expect(screen.queryByRole('link', { name: item.title })).not.toBeInTheDocument();
});

it('refreshes an untouched grading form when a newer draft arrives', async () => {
  let current = [grade];
  const { client } = setup({ role: 'lecturer', revisions: () => current });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  expect(await screen.findByLabelText('Điểm')).toHaveValue('8,25');
  current = [{ ...grade, grade: 9, comment: 'Bản mới' }];
  await client.invalidateQueries({ queryKey: ['assignments'] });
  await waitFor(() => expect(screen.getByLabelText('Điểm')).toHaveValue('9'));
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Bản mới');
  expect(screen.queryByText(/được cập nhật ở nơi khác/)).not.toBeInTheDocument();
});

it('keeps lecturer edits and warns when the draft changed elsewhere', async () => {
  let current = [grade];
  const { client } = setup({ role: 'lecturer', revisions: () => current });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Đang sửa' } });
  current = [{ ...grade, grade: 9, comment: 'Bản mới' }];
  await client.invalidateQueries({ queryKey: ['assignments'] });
  expect(await screen.findByText(/được cập nhật ở nơi khác/)).toBeInTheDocument();
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Đang sửa');
  fireEvent.click(screen.getByRole('button', { name: 'Dùng bản mới nhất' }));
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Bản mới');
  expect(screen.getByLabelText('Điểm')).toHaveValue('9');
});

it('asks before switching submission while grading is unsaved', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  setup({ role: 'lecturer', rosterVersions: [version, { ...version, id: 'v2', version_id: 'v2', version_no: 2 }] });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Chưa lưu' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nguyễn An' }));
  expect(confirm).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Phiên bản bài nộp'), { target: { value: 'v1' } });
  expect(confirm).toHaveBeenCalledWith('Bỏ phần chấm chưa lưu?');
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Chưa lưu');
  confirm.mockReturnValue(true);
  fireEvent.change(screen.getByLabelText('Phiên bản bài nộp'), { target: { value: 'v1' } });
  expect(screen.getByLabelText('Phiên bản bài nộp')).toHaveValue('v1');
  confirm.mockRestore();
});

it('detects a remote change that lands while the lecturer save is in flight', async () => {
  let current = [grade];
  let release!: () => void;
  const saved = { ...grade, revision_id: 'g1', grade: 7, comment: 'Của tôi' };
  const { client } = setup({ role: 'lecturer', revisions: () => current, write: () => new Promise(resolve => { release = () => resolve(response(saved)); }) });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Điểm'), { target: { value: '7' } });
  fireEvent.change(screen.getByLabelText('Nhận xét'), { target: { value: 'Của tôi' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  current = [{ ...grade, grade: 9, comment: 'Người khác' }];
  await client.invalidateQueries({ queryKey: ['assignments', 'a1', 'version'] });
  release();
  await screen.findByText('Đã lưu nháp.');
  await waitFor(() => expect(screen.getByLabelText('Nhận xét')).toHaveValue('Người khác'));
});

it('asks before closing the assignment editor only when it has changes', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  setup({ role: 'lecturer', detail: false });
  fireEvent.click(await screen.findByRole('button', { name: 'Tạo bài tập' }));
  fireEvent.keyDown(await screen.findByRole('dialog'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(confirm).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Tạo bài tập' }));
  const title = await screen.findByLabelText('Tiêu đề');
  fireEvent.change(title, { target: { value: 'Bài mới' } });
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(confirm).toHaveBeenCalledWith('Bỏ các thay đổi chưa lưu?');
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(screen.getByLabelText('Tiêu đề')).toHaveValue('Bài mới');
  fireEvent.change(title, { target: { value: '' } });
  confirm.mockClear();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(confirm).not.toHaveBeenCalled();
  confirm.mockRestore();
});

it('drops cached lecturer assignments when the class role becomes student', () => {
  const client = new QueryClient();
  client.setQueryData(['assignments', 'c1', 'list', 'lecturer'], [{ ...item, status: 'draft', title: 'Bài nháp bí mật' }]);
  client.setQueryData(['assignments', 'c1', 'detail', 'lecturer', 'a1'], { ...item, status: 'draft' });
  client.setQueryData(['assignments', 'c2', 'list', 'lecturer'], [item]);
  reconcileAssignmentRole(client, 'c1', 'student');
  expect(client.getQueryData(['assignments', 'c1', 'list', 'lecturer'])).toBeUndefined();
  expect(client.getQueryData(['assignments', 'c1', 'detail', 'lecturer', 'a1'])).toBeUndefined();
  expect(client.getQueryData(['assignments', 'c2', 'list', 'lecturer'])).toEqual([item]);
});

it('invalidates class progress after a successful submission', async () => {
  const { client } = setup({ write: async () => response({ version_id: 'v2' }, 201) });
  const spy = vi.spyOn(client, 'invalidateQueries');
  fireEvent.change(await screen.findByLabelText('Bài làm'), { target: { value: 'int main() {}' } });
  fireEvent.click(screen.getByRole('button', { name: 'Nộp bài' }));
  await screen.findByText('Đã nộp bài.');
  expect(spy).toHaveBeenCalledWith({ queryKey: ['progress', 'c1'] });
});

it('restores unsaved grading after leaving the page and clears it once saved', async () => {
  let saved = false;
  setup({ role: 'lecturer', write: async () => { saved = true; return response({ ...grade, revision_id: 'g2', revision_no: 2, comment: 'Đang sửa' }); } });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Đang sửa' } });
  expect(JSON.parse(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')!).comment).toBe('Đang sửa');
  cleanup(); // In-app navigation unmounts the page.
  setup({ role: 'lecturer', write: async () => { saved = true; return response({ ...grade, revision_id: 'g2', revision_no: 2, comment: 'Đang sửa' }); } });
  expect(await screen.findByLabelText('Nhận xét')).toHaveValue('Đang sửa');
  expect(screen.getByText('Đã khôi phục phần chấm chưa lưu.')).toBeInTheDocument();
  expect(screen.queryByText(/được cập nhật ở nơi khác/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await waitFor(() => expect(saved).toBe(true));
  await waitFor(() => expect(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')).toBeNull());
});

it('warns when a restored grading draft is older than the latest revision', async () => {
  setup({ role: 'lecturer' });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Bản của tôi' } });
  cleanup();
  setup({ role: 'lecturer', revisions: () => [{ ...grade, revision_id: 'g9', revision_no: 2, grade: 9, comment: 'Người khác sửa' }] });
  expect(await screen.findByLabelText('Nhận xét')).toHaveValue('Bản của tôi');
  expect(screen.getByText(/được cập nhật ở nơi khác/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Dùng bản mới nhất' }));
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Người khác sửa');
  await waitFor(() => expect(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')).toBeNull());
});

it('discards the stored grading draft when the lecturer confirms switching away', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  setup({ role: 'lecturer', rosterVersions: [version, { ...version, id: 'v2', version_id: 'v2', version_no: 2 }] });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  await screen.findByLabelText('Phiên bản bài nộp');
  fireEvent.change(screen.getByLabelText('Phiên bản bài nộp'), { target: { value: 'v1' } });
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Sẽ bỏ' } });
  expect(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')).not.toBeNull();
  fireEvent.change(screen.getByLabelText('Phiên bản bài nộp'), { target: { value: 'v2' } });
  expect(confirm).toHaveBeenCalledWith('Bỏ phần chấm chưa lưu?');
  expect(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')).toBeNull();
  confirm.mockRestore();
});

it('clears the grading draft when a save finishes after the lecturer left the page', async () => {
  let finish: (value: Response) => void = () => undefined;
  const write = () => new Promise<Response>(resolve => { finish = resolve; });
  setup({ role: 'lecturer', write });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Đang lưu' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await waitFor(() => expect(screen.getByLabelText('Nhận xét')).toBeDisabled());
  cleanup();
  finish(response({ ...grade, revision_id: 'g2', revision_no: 2, comment: 'Đang lưu' }));
  await waitFor(() => expect(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')).toBeNull());
});

it('keeps a newer grading draft when an earlier save finishes late', async () => {
  let finish: (value: Response) => void = () => undefined;
  const write = () => new Promise<Response>(resolve => { finish = resolve; });
  setup({ role: 'lecturer', write });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Bản A' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await waitFor(() => expect(screen.getByLabelText('Nhận xét')).toBeDisabled());
  cleanup(); // The lecturer leaves while A is saving, then comes back and types B.
  setup({ role: 'lecturer' });
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Bản B' } });
  expect(JSON.parse(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')!).comment).toBe('Bản B');
  finish(response({ ...grade, revision_id: 'g2', revision_no: 2, comment: 'Bản A' }));
  await new Promise(resolve => setTimeout(resolve, 20));
  expect(JSON.parse(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')!).comment).toBe('Bản B');
  expect(screen.getByLabelText('Nhận xét')).toHaveValue('Bản B');
});

it('keeps a retyped grading draft on a newer baseline when an old save finishes late', async () => {
  let finish: (value: Response) => void = () => undefined;
  const write = () => new Promise<Response>(resolve => { finish = resolve; });
  setup({ role: 'lecturer', write });
  fireEvent.click(await screen.findByRole('button', { name: 'Nguyễn An' }));
  fireEvent.change(await screen.findByLabelText('Nhận xét'), { target: { value: 'Bản A' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
  await waitFor(() => expect(screen.getByLabelText('Nhận xét')).toBeDisabled());
  cleanup(); // Meanwhile a colleague saved B; the lecturer takes B as the base and types A again.
  setup({ role: 'lecturer', revisions: () => [{ ...grade, revision_id: 'g9', revision_no: 2, comment: 'Bản B' }] });
  fireEvent.click(await screen.findByRole('button', { name: 'Dùng bản mới nhất' }));
  fireEvent.change(screen.getByLabelText('Nhận xét'), { target: { value: 'Bản A' } });
  finish(response({ ...grade, revision_id: 'g2', revision_no: 2, comment: 'Bản A' }));
  await new Promise(resolve => setTimeout(resolve, 20));
  expect(JSON.parse(sessionStorage.getItem('dutlearn:draft:u1:grade:v1')!).comment).toBe('Bản A');
});

it('danh sách bài tập bị 404 rồi lỗi máy chủ vẫn ẩn bài cũ', async () => {
  const mock = setup({ role: 'lecturer', detail: false, assignment: { ...item, status: 'draft', title: 'Bài nháp riêng' } });
  expect(await screen.findByText('Bài nháp riêng')).toBeInTheDocument();
  const ok = mock.getMockImplementation()!;
  const listWith = async (status: number) => {
    mock.mockImplementation(async (path: string, init: RequestInit = {}) => path === '/api/classes/c1/assignments' ? response({ error: { code: 'x', message: 'Lỗi tải.' } }, status) : ok(path, init));
    await act(async () => { await mock.client.refetchQueries({ queryKey: ['assignments', 'c1', 'list'] }); });
  };
  await listWith(404);
  await waitFor(() => expect(screen.queryByText('Bài nháp riêng')).not.toBeInTheDocument());
  await listWith(503);
  await screen.findByText('Lỗi tải.');
  expect(screen.queryByText('Bài nháp riêng')).not.toBeInTheDocument();
});

it('danh sách bài nộp bị 404 rồi lỗi máy chủ vẫn ẩn tên sinh viên', async () => {
  const mock = setup({ role: 'lecturer' });
  expect(await screen.findByRole('button', { name: 'Nguyễn An' })).toBeInTheDocument();
  const ok = mock.getMockImplementation()!;
  const rosterWith = async (status: number) => {
    mock.mockImplementation(async (path: string, init: RequestInit = {}) => path === '/api/assignments/a1/submissions' ? response({ error: { code: 'x', message: 'Lỗi danh sách.' } }, status) : ok(path, init));
    await act(async () => { await mock.client.refetchQueries({ queryKey: ['assignments', 'a1', 'roster'] }); });
  };
  await rosterWith(404);
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Nguyễn An' })).not.toBeInTheDocument());
  await rosterWith(503);
  await screen.findByText('Lỗi danh sách.');
  expect(screen.queryByRole('button', { name: 'Nguyễn An' })).not.toBeInTheDocument();
});

it('danh sách bài nộp đang giữ sau lỗi máy chủ bị ẩn khi một yêu cầu khác bị từ chối', async () => {
  const mock = setup({ role: 'lecturer' });
  expect(await screen.findByRole('button', { name: 'Nguyễn An' })).toBeInTheDocument();
  const ok = mock.getMockImplementation()!;
  mock.mockImplementation(async (path: string, init: RequestInit = {}) => path === '/api/assignments/a1/submissions' ? response({ error: { code: 'x', message: 'Lỗi danh sách.' } }, 503) : path === '/api/refused' ? response({ error: { code: 'forbidden', message: 'Không có quyền.' } }, 403) : ok(path, init));
  await act(async () => { await mock.client.refetchQueries({ queryKey: ['assignments', 'a1', 'roster'] }); });
  await screen.findByText('Lỗi danh sách.');
  expect(screen.getByRole('button', { name: 'Nguyễn An' })).toBeInTheDocument(); // a server error alone keeps the list
  await act(async () => { await apiFetch('/refused', { method: 'POST' }).catch(() => undefined); });
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Nguyễn An' })).not.toBeInTheDocument());
});
it('bài đã quá hạn: hiện "Đã quá hạn" và báo sinh viên lần nộp sẽ bị ghi muộn', async () => {
  setup({ assignment: { ...item, due_at: '2020-01-01T00:00:00Z' } });
  expect(await screen.findByText('Đã quá hạn')).toBeInTheDocument();
  expect(screen.getByText('Bạn vẫn nộp được; lần nộp sau hạn được ghi là nộp muộn.')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: '← Bài tập' })).toBeInTheDocument();
});
it('giảng viên thấy "Đã quá hạn" nhưng không có lời nhắn cho sinh viên', async () => {
  setup({ role: 'lecturer', assignment: { ...item, due_at: '2020-01-01T00:00:00Z' } });
  expect(await screen.findByText('Đã quá hạn')).toBeInTheDocument();
  expect(screen.queryByText(/lần nộp sau hạn/)).not.toBeInTheDocument();
});

it('the time left before a deadline is rounded down, never up', () => {
  const now = Date.parse('2026-12-19T10:00:00Z');
  const at = (ms: number) => new Date(now + ms).toISOString();
  const hour = 3600000;
  expect(deadlineLabel(at(-1), now)).toBe('Đã quá hạn');
  expect(deadlineLabel(at(30 * 60000), now)).toBe('Còn dưới 1 giờ');
  expect(deadlineLabel(at(hour), now)).toBe('Còn 1 giờ');
  expect(deadlineLabel(at(23.9 * hour), now)).toBe('Còn 23 giờ');
  expect(deadlineLabel(at(24 * hour), now)).toBe('Còn 1 ngày');
  expect(deadlineLabel(at(47 * hour), now)).toBe('Còn 1 ngày 23 giờ');
  expect(deadlineLabel(at(72 * hour), now)).toBe('Còn 3 ngày');
});

it('the deadline warns a student only while there is still something to hand in', async () => {
  const past = '2020-01-01T00:00:00Z';
  setup({ detail: false, assignments: [
    { ...item, id: 'a1', title: 'Chưa nộp', due_at: past },
    { ...item, id: 'a2', title: 'Đã nộp', due_at: past, my_versions: 2 },
    { ...item, id: 'a3', title: 'Đã đóng', due_at: past, status: 'closed', my_versions: 1 },
  ] });
  const card = async (title: string) => (await screen.findByRole('link', { name: title })).closest('li')!;
  expect(within(await card('Chưa nộp')).getByText('Đã quá hạn')).toHaveClass('pill-bad');
  expect(within(await card('Đã nộp')).getByText('Đã hết hạn')).toHaveClass('pill-neutral');
  expect(within(await card('Đã nộp')).queryByText('Đã quá hạn')).not.toBeInTheDocument();
  expect(within(await card('Đã đóng')).queryByText(/hạn$/)).not.toBeInTheDocument();
});

it('the score column says "Chưa chấm" only for a submission waiting for a grade', async () => {
  const student = (id: string, full_name: string) => ({ id, full_name, email: `${id}@example.test` });
  setup({ role: 'lecturer', roster: [
    { student: student('s1', 'Có bài'), versions: [version], latest_grade: null },
    { student: student('s2', 'Không có bài'), versions: [], latest_grade: null },
  ] });
  const row = async (name: string) => (await screen.findByRole('button', { name })).closest('tr')!;
  expect((await row('Có bài')).cells[3]).toHaveTextContent(/^Chưa chấm$/);
  expect((await row('Không có bài')).cells[3]).toHaveTextContent(/^—Không có bài để chấm$/);
});

it('chỉ hạn còn từ 3 ngày trở xuống mới coi là gấp', () => {
  const now = Date.parse('2026-12-22T10:00:00Z'); const at = (days: number) => new Date(now + days * 86400000).toISOString();
  expect([isUrgent(at(-1), now), isUrgent(at(0.5), now), isUrgent(at(3), now), isUrgent(at(3.1), now), isUrgent(at(13), now), isUrgent(null, now)]).toEqual([true, true, true, false, false, false]);
});
