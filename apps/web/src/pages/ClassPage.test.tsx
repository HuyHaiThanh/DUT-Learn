import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '@/App';
import type { ClassDetail, Lesson, Me } from '@/api/types';
import type { Material } from '@/features/materials';

const published: Lesson = { id: 'l1', title: 'Mảng một chiều', position: 2, is_published: true };
const draft: Lesson = { id: 'l2', title: 'Con trỏ', position: 2, is_published: false };
const classroom: ClassDetail = { id: 'c1', course_id: 'course', course_code: 'KTLT', course_name: 'Kỹ thuật lập trình', role: 'student', code: 'KTLT-01', term: '2026-2027.1', status: 'open', content_version: 0, lessons: [published] };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function setup(options: { path?: string; lecturer?: boolean; lessons?: Lesson[]; materials?: Material[]; status?: number; write?: (path: string, init: RequestInit) => Response | Promise<Response>; read?: () => Promise<Response> } = {}) {
  const role = options.lecturer ? 'lecturer' : 'student';
  const me: Me = { id: 'u1', email: 'u@example.test', full_name: 'Nguyễn An', system_role: 'user', classes: [{ class_id: 'c1', role }] };
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => {
    if (path === '/api/auth/me') return response(me);
    if (path === '/api/classes/c1/materials') return response(options.materials ?? []);
    if (path === '/api/classes/c1' && !init?.method) return options.read?.() ?? (options.status ? response({ error: { message: 'Lỗi tải lớp' } }, options.status) : response({ ...classroom, role, lessons: options.lessons ?? classroom.lessons }));
    if (init?.method) return options.write?.(path, init) ?? response(published);
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[options.path ?? '/lop/c1']}><App /></MemoryRouter></QueryClientProvider>);
  return { mock, client };
}
afterEach(() => vi.unstubAllGlobals());

it.each([204, 409])('xóa bài học qua xác nhận, kết quả %s', async status => {
  const { mock } = setup({ lecturer: true, write: () => status === 204 ? new Response(null, { status }) : response({ error: { code: 'lesson_in_use', message: 'Bài học còn dữ liệu tham chiếu.' } }, status) });
  fireEvent.click(await screen.findByRole('button', { name: `Xóa bài học: ${published.title}` }));
  expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
  expect(screen.getByRole('button', { name: 'Hủy' })).toHaveFocus();
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  if (status === 409) expect(await screen.findByRole('alert')).toHaveTextContent('Bài học còn dữ liệu tham chiếu.');
  else await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(mock.mock.calls.find(([, init]) => init?.method === 'DELETE')?.[0]).toBe('/api/lessons/l1');
});

it('SV thấy học liệu theo bài và học liệu chung, liên kết tới đúng bản công bố', async () => {
  setup({ materials: [
    { id: 'm1', title: 'Giáo trình mảng', lesson_id: 'l1', kind: 'pdf', active_version_id: 'v1', page_count: 12 },
    { id: 'm2', title: 'Tài liệu tham khảo', lesson_id: null, kind: 'text', active_version_id: 'v2', page_count: 2 },
  ] });
  expect(await screen.findByRole('link', { name: /Giáo trình mảng/ })).toHaveAttribute('href', '/doc/v1?page=1');
  expect(screen.getByRole('link', { name: /Tài liệu tham khảo/ })).toHaveAttribute('href', '/doc/v2?page=1');
  expect(screen.getByRole('heading', { name: 'Học liệu chung của lớp' })).toBeInTheDocument();
  expect(screen.queryByText('Chưa có học liệu')).not.toBeInTheDocument();
});

it('SV chỉ thấy bài công bố, chưa có học liệu và link về đúng vai trò', async () => {
  setup({ lessons: [published, draft] });
  expect(await screen.findByRole('heading', { name: classroom.course_name })).toBeInTheDocument();
  expect(screen.getByText('KTLT-01 · Học kỳ 1, 2026–2027')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: published.title })).toBeInTheDocument();
  expect(screen.queryByText(draft.title)).not.toBeInTheDocument();
  expect(await screen.findByText('Chưa có học liệu')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Thêm bài học' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Lớp của tôi' })).toHaveAttribute('href', '/hoc');
});
it('SV có trạng thái rỗng', async () => {
  setup({ lessons: [] });
  expect(await screen.findByText('Giảng viên chưa công bố bài học nào.')).toBeInTheDocument();
});
it('GV thấy nhãn, mở thêm bài, focus và Escape trả focus', async () => {
  setup({ lecturer: true, lessons: [published, draft] });
  expect(await screen.findByText('Nháp')).toBeInTheDocument();
  expect(screen.getByText('Đã công bố')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Lớp của tôi' })).toHaveAttribute('href', '/giang-day');
  const trigger = screen.getByRole('button', { name: 'Thêm bài học' });
  trigger.focus(); fireEvent.click(trigger);
  expect(screen.getByRole('dialog')).toHaveTextContent('Thêm bài học');
  expect(screen.getByLabelText('Tiêu đề')).toHaveFocus();
  fireEvent.keyDown(screen.getByLabelText('Tiêu đề'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
});
it('GV được báo học liệu đã công bố nằm trong bài học nháp', async () => {
  const material = (id: string, title: string, lesson_id: string, extra: Partial<Material> = {}): Material => ({ id, title, lesson_id, kind: 'pdf', visibility: 'students', active_version_id: `v-${id}`, versions: [{ id: `v-${id}`, version_no: 1, status: 'published', error: null }], ...extra });
  setup({ lecturer: true, lessons: [published, draft], materials: [
    material('m1', 'Giáo trình con trỏ', draft.id),
    material('m2', 'Giáo trình mảng', published.id),
    material('m3', 'Ghi chú riêng', draft.id, { visibility: 'lecturers' }),
    material('m4', 'Bản chưa công bố', draft.id, { active_version_id: null, versions: [] }),
  ] });
  const row = async (title: string) => within((await screen.findByRole('heading', { name: title, level: 3 })).closest('li') as HTMLElement);
  expect((await row('Giáo trình con trỏ')).getByText(/Bài học đang là nháp/)).toBeInTheDocument();
  for (const title of ['Giáo trình mảng', 'Ghi chú riêng', 'Bản chưa công bố']) expect((await row(title)).queryByText(/Bài học đang là nháp/)).not.toBeInTheDocument();
});
it('thêm bài gửi tiêu đề trim, CSRF và tải lại lớp', async () => {
  const { mock } = setup({ lecturer: true });
  fireEvent.click(await screen.findByRole('button', { name: 'Thêm bài học' }));
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: '  Bài mới  ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu bài học' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method === 'POST')!;
  expect(path).toBe('/api/classes/c1/lessons');
  expect(JSON.parse(String(init?.body))).toEqual({ title: 'Bài mới' });
  expect(new Headers(init?.headers).get('X-DUT-CSRF')).toBe('1');
  expect(mock.mock.calls.filter(([path]) => path === '/api/classes/c1')).toHaveLength(2);
});
it.each([403, 404, 409, 422])('đổi tên giữ dữ liệu và lỗi %s tại hộp thoại', async status => {
  setup({ lecturer: true, write: () => response({ error: { message: `Lỗi ${status}` } }, status) });
  fireEvent.click(await screen.findByRole('button', { name: `Đổi tên: ${published.title}` }));
  expect(screen.getByLabelText('Tiêu đề')).toHaveValue(published.title);
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: 'Tên mới' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu bài học' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(`Lỗi ${status}`);
  expect(screen.getByLabelText('Tiêu đề')).toHaveValue('Tên mới');
});
it.each([true, false])('công bố/ẩn=%s chỉ gửi khi xác nhận', async isPublished => {
  const lesson = { ...published, is_published: isPublished };
  const { mock } = setup({ lecturer: true, lessons: [lesson] });
  const trigger = await screen.findByRole('button', { name: `${isPublished ? 'Ẩn bài học' : 'Công bố bài học'}: ${lesson.title}` });
  // The label already names the action; aria-pressed made a published lesson read as "Ẩn, pressed".
  expect(trigger).not.toHaveAttribute('aria-pressed');
  fireEvent.click(trigger);
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Hủy' })).toHaveFocus());
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method === 'PATCH')!;
  expect(path).toBe('/api/lessons/l1');
  expect(JSON.parse(String(init?.body))).toEqual({ is_published: !isPublished });
});
it('đổi thứ tự xử lý position trùng và vô hiệu hai biên', async () => {
  const { mock } = setup({ lecturer: true, lessons: [published, draft] });
  expect(await screen.findByRole('button', { name: `Đưa lên: ${published.title}` })).toBeDisabled();
  expect(screen.getByRole('button', { name: `Đưa xuống: ${draft.title}` })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: `Đưa lên: ${draft.title}` }));
  await waitFor(() => expect(mock.mock.calls.filter(([, init]) => init?.method === 'PATCH')).toHaveLength(2));
  const writes = mock.mock.calls.filter(([, init]) => init?.method === 'PATCH');
  expect(writes.map(([path, init]) => [path, JSON.parse(String(init?.body))])).toEqual([
    ['/api/lessons/l2', { position: 0 }], ['/api/lessons/l1', { position: 1 }],
  ]);
});
it('đang gửi chặn đóng và gửi lặp', async () => {
  let resolve!: (value: Response) => void;
  const { mock } = setup({ lecturer: true, write: () => new Promise<Response>(r => { resolve = r; }) });
  fireEvent.click(await screen.findByRole('button', { name: 'Thêm bài học' }));
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: 'Mới' } });
  const form = screen.getByRole('form', { name: 'Thêm bài học' });
  fireEvent.submit(form);
  expect(await screen.findByRole('button', { name: 'Đang lưu…' })).toBeDisabled();
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  fireEvent.submit(form);
  expect(mock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1);
  await act(async () => resolve(response(published)));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});
it('404 có thông báo và link về', async () => {
  setup({ status: 404 });
  expect(await screen.findByRole('alert')).toHaveTextContent('Không tìm thấy lớp hoặc bạn không có quyền xem.');
  expect(screen.getByRole('link', { name: 'Lớp của tôi' })).toHaveAttribute('href', '/hoc');
});
it('đang tải và lỗi mạng có thể thử lại', async () => {
  let resolve!: (value: Response) => void;
  setup({ read: () => new Promise<Response>(r => { resolve = r; }) });
  expect(await screen.findByText('Đang tải lớp…')).toHaveAttribute('role', 'status');
  await act(async () => resolve(response({}, 500)));
  expect(await screen.findByRole('alert')).toHaveTextContent('Không thể kết nối máy chủ');
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await act(async () => resolve(response(classroom)));
  expect(await screen.findByRole('heading', { name: classroom.course_name })).toBeInTheDocument();
});
it('401 chuyển đăng nhập', async () => {
  setup({ status: 401 });
  expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
  expect(screen.getByLabelText('Email')).toBeInTheDocument();
});

it.each([
  ['/lop/c1', 'Bài học'],
  ['/lop/c1/bai-tap', 'Bài tập'],
  ['/lop/c1/bai-tap/new', 'Bài tập'],
  ['/lop/c1/luyen-tap', 'Luyện tập'],
  ['/lop/c1/luyen-tap/new', 'Luyện tập'],
  ['/lop/c1/tien-do', 'Tiến độ'],
])('class navigation selects the current section at %s', async (path, active) => {
  const { mock } = setup({ path });
  const nav = await screen.findByRole('navigation', { name: 'Nội dung lớp' });
  const links = within(nav).getAllByRole('link');
  expect(links).toHaveLength(6);
  expect(links.map(link => [link.textContent, link.getAttribute('href')])).toEqual([
    ['Bài học', '/lop/c1'], ['Bài tập', '/lop/c1/bai-tap'],
    ['Luyện tập', '/lop/c1/luyen-tap'], ['Tiến độ', '/lop/c1/tien-do'], ['Hỏi đáp', '/lop/c1/hoi-dap'], ['Ghi chú', '/lop/c1/ghi-chu'],
  ]);
  for (const link of links) {
    if (link.textContent === active) expect(link).toHaveAttribute('aria-current', 'page');
    else expect(link).not.toHaveAttribute('aria-current');
  }
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
  expect(mock.mock.calls.filter(([url]) => url === '/api/classes/c1')).toHaveLength(1);
  if (active !== 'Bài học') {
    // Section pages own their content; the layout must not load lesson materials for them.
    expect(mock.mock.calls.some(([url]) => url.endsWith('/materials'))).toBe(false);
  }
});
it('switching class sections retains the layout and cached class', async () => {
  const { mock } = setup();
  const nav = await screen.findByRole('navigation', { name: 'Nội dung lớp' });
  fireEvent.click(within(nav).getByRole('link', { name: 'Bài tập' }));
  expect(await screen.findByRole('heading', { level: 2, name: 'Bài tập' })).toBeInTheDocument();
  expect(within(nav).getByRole('link', { name: 'Bài tập' })).toHaveAttribute('aria-current', 'page');
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(classroom.course_name);
  expect(mock.mock.calls.filter(([url]) => url === '/api/classes/c1')).toHaveLength(1);
});
it.each(['bai-tap', 'luyen-tap', 'tien-do'])('layout handles 404 before rendering %s', async section => {
  const { mock } = setup({ path: `/lop/c1/${section}`, status: 404 });
  expect(await screen.findByRole('alert')).toHaveTextContent('Không tìm thấy lớp hoặc bạn không có quyền xem.');
  expect(screen.queryByRole('navigation', { name: 'Nội dung lớp' })).not.toBeInTheDocument();
  expect(screen.queryByText('Mục này đang được xây dựng.')).not.toBeInTheDocument();
  expect(mock.mock.calls.some(([url]) => url.endsWith('/materials'))).toBe(false);
});


it('removes lecturer materials when the same class becomes student', async () => {
  const secret: Material = { id: 'secret', title: 'Lecturer secret', lesson_id: 'l1', kind: 'pdf', visibility: 'lecturers', active_version_id: 'secret-version' };
  const { mock, client } = setup({ lecturer: true, materials: [secret] });
  await screen.findByRole('link', { name: /Lecturer secret/ });
  let release!: (value: Response) => void;
  mock.mockImplementation(async (path: string) => {
    if (path === '/api/classes/c1') return response(classroom);
    if (path === '/api/classes/c1/materials') return new Promise<Response>(resolve => { release = resolve; });
    throw new Error(`Unexpected ${path}`);
  });
  await act(async () => { await client.invalidateQueries({ queryKey: ['class', 'c1'] }); });
  await waitFor(() => expect(screen.queryByRole('link', { name: /Lecturer secret/ })).not.toBeInTheDocument());
  expect(client.getQueryCache().findAll({ queryKey: ['materials', 'c1'] }).every(query => query.queryKey[2] === 'student')).toBe(true);
  await act(async () => { release(response([])); });
});

it.each([403, 404, 500])('hides old lesson and general materials after refetch error %s', async status => {
  const items: Material[] = [
    { id: 'm1', title: 'Old lesson material', lesson_id: 'l1', kind: 'pdf', active_version_id: 'v1' },
    { id: 'm2', title: 'Old general material', lesson_id: null, kind: 'pdf', active_version_id: 'v2' },
  ];
  const { mock, client } = setup({ materials: items });
  await screen.findByRole('link', { name: /Old lesson material/ });
  expect(screen.getByRole('link', { name: /Old general material/ })).toBeInTheDocument();
  mock.mockImplementation(async () => response({ error: { code: 'forbidden', message: 'Không có quyền xem.' } }, status));
  await act(async () => { await client.invalidateQueries({ queryKey: ['materials', 'c1'] }); });
  expect(await screen.findByRole('alert')).toHaveTextContent('Không có quyền xem.');
  expect(screen.queryByRole('link', { name: /Old lesson material/ })).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Old general material/ })).not.toBeInTheDocument();
});

it('SV thu/mở chương, thấy số mục đã mở, đọc tiếp và nhãn thời lượng', async () => {
  sessionStorage.clear();
  const second: Lesson = { id: 'l3', title: 'Con trỏ', position: 3, is_published: true };
  setup({ lessons: [published, second], materials: [
    { id: 'm1', title: 'Slide mảng', lesson_id: 'l1', kind: 'pdf', source_format: 'slides', active_version_id: 'v1', page_count: 44, opened: true, last_page: 11 },
    { id: 'm2', title: 'Bài đọc mảng', lesson_id: 'l1', kind: 'pdf', source_format: 'document', active_version_id: 'v2', page_count: 3, opened: false, published_at: new Date().toISOString() },
    { id: 'm3', title: 'Slide con trỏ', lesson_id: 'l3', kind: 'pdf', source_format: 'slides', active_version_id: 'v3', page_count: 5, opened: true, last_page: null },
  ] });
  const resume = await screen.findByRole('link', { name: /Slide mảng/ });
  expect(resume).toHaveAttribute('href', '/doc/v1?page=12');
  expect(resume).toHaveTextContent('Slide · 44 trang · khoảng 44 phút');
  expect(resume).toHaveTextContent('Đọc tiếp trang 12');
  expect(screen.getByRole('link', { name: /Bài đọc mảng/ })).toHaveTextContent('Mới');
  expect(screen.getByRole('link', { name: /Slide con trỏ/ })).toHaveTextContent('Đã mở');
  expect(screen.getByText('1/2 mục đã mở')).toBeInTheDocument();
  const toggle = screen.getByRole('button', { name: published.title });
  expect(toggle).toHaveAttribute('aria-expanded', 'true');
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  expect(screen.queryByRole('link', { name: /Slide mảng/ })).not.toBeInTheDocument();
  expect(JSON.parse(sessionStorage.getItem('dutlearn:collapsed:c1') ?? '[]')).toEqual(['l1']);
  fireEvent.click(screen.getByRole('button', { name: 'Thu gọn tất cả' }));
  expect(screen.queryByRole('link', { name: /Slide con trỏ/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Mở rộng tất cả' }));
  expect(screen.getByRole('link', { name: /Slide mảng/ })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /Slide con trỏ/ })).toBeInTheDocument();
});
