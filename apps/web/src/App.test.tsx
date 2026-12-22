import { StrictMode } from 'react';
import { act, cleanup, render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider, focusManager } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from '@/App';
import type { Me, ClassSummary } from '@/api/types';
const student: Me = { id: 'u1', full_name: 'Nguyễn An', email: 'an@example.test', system_role: 'user', classes: [{ class_id: 'c1', role: 'student' }] };
const classSummary: ClassSummary = { id: 'c1', course_id: 'course', course_code: 'KTLT', course_name: 'Kỹ thuật lập trình', role: 'student', code: 'KTLT-01', term: '2026-2027.1', status: 'open', content_version: 1 };
const lecturer: Me = { ...student, classes: [{ class_id: 'c1', role: 'lecturer' }] };
function response(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }); }
function mockApi(me = student, classes: ClassSummary[] = []) {
  return vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return response(me);
    if (path === '/api/classes') return response(classes);
    if (path === '/api/me/continue') return response(null);
    if (path === '/api/me/notifications') return response({ items: [], due_soon: [], unread_count: 0 });
    if (path === '/api/classes/c1/announcements') return response([]);
    if (path === '/api/classes/c1') return response({ ...classSummary, lessons: [] });
    if (path === '/api/classes/c1/materials' || path === '/api/classes/c1/assignments') return response([]);
    if (path === '/api/admin/users') return response([]);
    if (path === '/api/auth/login') return response({});
    if (path === '/api/auth/logout') return new Response(null, { status: 204 });
    throw new Error(`Unexpected request ${path}`);
  });
}
function Path() { const location = useLocation(); return <output aria-label="Đường dẫn">{location.pathname + location.search + location.hash}</output>; }
function mount(path = '/hoc') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><App /><Path /></MemoryRouter></QueryClientProvider>);
  return client;
}
function submit() {
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'an@example.test' } });
  fireEvent.change(screen.getByLabelText('Mật khẩu'), { target: { value: 'test-password' } });
  fireEvent.submit(screen.getByRole('button', { name: 'Đăng nhập' }).closest('form')!);
}
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.useRealTimers(); });

it('the open user menu does not hide the page from assistive technology', async () => {
  vi.stubGlobal('fetch', mockApi()); mount();
  const trigger = await screen.findByRole('button', { name: /Nguyễn An/ });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  await screen.findByRole('menuitem', { name: 'Đổi mật khẩu' });
  expect(trigger.closest('[aria-hidden="true"]')).toBeNull();
  expect(screen.getByRole('link', { name: 'Học tập' })).toBeInTheDocument();
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
});

it('menu người dùng mở hộp đổi mật khẩu và hỗ trợ hủy', async () => {
  vi.stubGlobal('fetch', mockApi()); mount();
  const trigger = await screen.findByRole('button', { name: /Nguyễn An/ });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Đổi mật khẩu' }));
  expect(await screen.findByRole('dialog')).toHaveTextContent('Đổi mật khẩu');
  await waitFor(() => expect(screen.getByLabelText('Mật khẩu hiện tại')).toHaveFocus());
  fireEvent.click(screen.getByRole('button', { name: 'Hủy' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
});

it('dashboard uses real assignment flags, hides null continuation and never fetches individual grades', async () => {
  const base = mockApi(student, [classSummary]);
  const assignment = { id: 'a1', title: 'Bài con trỏ', status: 'published', my_versions: 0, due_at: '2099-11-30T16:59:00Z', my_grade_published: false };
  const mock = vi.fn(async (path: string) => path === '/api/classes/c1/assignments'
    ? response([assignment, { ...assignment, id: 'a2', title: 'Bài đã chấm', my_versions: 1, my_grade_published: true }, { ...assignment, id: 'a3', title: 'Bài đã đóng', status: 'closed' }]) : base(path));
  vi.stubGlobal('fetch', mock); mount();
  const tasks = await screen.findByRole('region', { name: 'Việc cần làm' });
  await screen.findByRole('link', { name: /Bài con trỏ/ });
  expect(tasks).toHaveTextContent('Kỹ thuật lập trình · chưa nộp');
  expect(tasks).not.toHaveTextContent('Bài đã đóng');
  expect(tasks).not.toHaveTextContent('Bài đã chấm');
  expect(screen.getByRole('link', { name: /Bài đã chấm — Đã có điểm/ })).toHaveAttribute('href', '/lop/c1/bai-tap/a2');
  expect(screen.queryByRole('link', { name: /Tiếp tục đọc/ })).not.toBeInTheDocument();
  expect(mock.mock.calls.some(([path]) => path.includes('/submissions/me'))).toBe(false);
});

it('kết quả mới: bốn bài nộp gần nhất kèm tên môn, phần còn lại sau nút Xem tất cả', async () => {
  const base = mockApi(student, [classSummary]);
  const graded = Array.from({ length: 6 }, (_, i) => ({ id: `g${i}`, title: `Bài ${i}`, status: 'closed', my_versions: 1, due_at: null, my_grade_published: true, my_last_submitted_at: `2026-12-0${i + 1}T10:00:00Z` }));
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/classes/c1/assignments' ? response(graded) : base(path))); mount();
  await screen.findByRole('heading', { name: 'Vừa có kết quả' });
  const titles = () => screen.getAllByRole('link', { name: /Đã có điểm/ }).map(l => l.textContent);
  expect(titles()).toHaveLength(4);
  expect(titles()[0]).toBe('Bài 5 — Đã có điểmKỹ thuật lập trình');
  fireEvent.click(screen.getByRole('button', { name: 'Xem tất cả (6)' }));
  expect(titles()).toHaveLength(6);
});

it('giảng viên: lớp nhiều việc đứng đầu, nhãn ghi số bài và số câu hỏi', async () => {
  const mine = ['c1', 'c2', 'c3'].map(id => ({ ...classSummary, id, code: id.toUpperCase(), role: 'lecturer' as const }));
  const base = mockApi(lecturer, mine);
  const counts: Record<string, number> = { c1: 1, c2: 0, c3: 10 };
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    const id = /classes\/(\w+)\/workbench/.exec(path)?.[1];
    return id ? response({ ungraded: counts[id] ? [{ assignment_id: 'a', title: 'Bài', count: counts[id] }] : [], open_questions: id === 'c3' ? 1 : 0, open_reports: 0, ai_drafts: 0, materials: [], gaps: [], week: {} }) : base(path);
  })); mount('/giang-day');
  expect(await screen.findByText('10 bài chưa chấm · 1 câu hỏi chưa trả lời')).toBeInTheDocument();
  await waitFor(() => expect(screen.getAllByRole('navigation', { name: /Liên kết nhanh/ }).map(n => n.getAttribute('aria-label'))).toEqual(['Liên kết nhanh C3', 'Liên kết nhanh C1', 'Liên kết nhanh C2']));
  expect(screen.getByText('Không có việc tồn đọng')).toBeInTheDocument();
});

it('dashboard shows the empty task message and hides results without published grades', async () => {
  vi.stubGlobal('fetch', mockApi(student, [classSummary])); mount();
  expect(await screen.findByText('Không có bài tập nào đang chờ nộp.')).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Vừa có kết quả' })).not.toBeInTheDocument();
});
it.each([
  [student, '/hoc', 'Chào An'],
  [lecturer, '/giang-day', 'Lớp phụ trách'],
  [{ ...student, system_role: 'admin' } as Me, '/quan-tri', 'Quản trị'],
])('đăng nhập và chuyển theo vai trò %#', async (me, path, heading) => {
  vi.stubGlobal('fetch', mockApi(me)); mount('/login'); submit();
  expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
  expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent(path);
});
it('401 từ me chuyển login và giữ đường dẫn quay lại', async () => {
  const fetchMock = mockApi();
  fetchMock.mockResolvedValueOnce(response({ error: { code: 'unauthorized' } }, 401));
  vi.stubGlobal('fetch', fetchMock); mount('/hoc?tab=lop#danh-sach');
  await screen.findByRole('button', { name: 'Đăng nhập' }); submit();
  await screen.findByRole('heading', { name: 'Chào An' });
  expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/hoc?tab=lop#danh-sach');
});
it('danh sách lớp rỗng', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [] })); mount();
  expect(await screen.findByText('Bạn chưa được ghi danh lớp nào')).toBeInTheDocument();
});
it.each([student, lecturer])('shows ended classes when the open-class API returns none %#', async me => {
  vi.stubGlobal('fetch', mockApi(me)); mount(me === lecturer ? '/giang-day' : '/hoc');
  expect(await screen.findByText('Các lớp của bạn đã kết thúc.')).toBeInTheDocument();
  expect(screen.queryByText('Bạn chưa được ghi danh lớp nào')).not.toBeInTheDocument();
});
it('hiển thị hai điều hướng khi có hai vai trò', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [...student.classes, { class_id: 'c2', role: 'lecturer' }] })); mount();
  expect(await screen.findByRole('link', { name: 'Giảng dạy' })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Học tập' })).toBeInTheDocument();
});
it.each([
  ['/hoc', 'page', null],
  ['/lop/c1', 'true', null],
  ['/lop/c1/bai-tap', 'true', null],
  ['/lop/c2', null, 'true'],
  ['/giang-day', null, 'page'],
])('the top bar marks the section of the user role in the class at %s', async (path, study, teach) => {
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [...student.classes, { class_id: 'c2', role: 'lecturer' }] })); mount(path);
  const nav = await screen.findByRole('navigation', { name: 'Điều hướng chính' });
  const check = (name: string, value: string | null) => { const link = within(nav).getByRole('link', { name }); if (value) expect(link).toHaveAttribute('aria-current', value); else expect(link).not.toHaveAttribute('aria-current'); };
  check('Học tập', study); check('Giảng dạy', teach);
});
it('lọc đúng vai trò và trạng thái sinh viên', async () => {
  // /classes is authoritative for membership (server-side); the page filters role and status.
  vi.stubGlobal('fetch', mockApi(student, [
    { ...classSummary, code: 'ĐÃ ĐÓNG', term: '2026', status: 'closed' },
    { ...classSummary, id: 'taught', code: 'GIẢNG DẠY', term: '2026', status: 'open', role: 'lecturer' },
  ])); mount('/hoc');
  await screen.findByText('Các lớp của bạn đã kết thúc.');
  expect(screen.queryByText(/GIẢNG DẠY/)).not.toBeInTheDocument();
  expect(screen.queryByText(/ĐÃ ĐÓNG/)).not.toBeInTheDocument();
});
it('lỗi mạng và thử lại danh sách lớp', async () => {
  const normalApi = mockApi();
  let classAttempts = 0;
  const fetchMock = vi.fn(async (path: string) => {
    if (path === '/api/classes' && classAttempts++ === 0) throw new TypeError('offline');
    return normalApi(path);
  });
  vi.stubGlobal('fetch', fetchMock); mount('/hoc');
  expect(await screen.findByRole('alert')).toHaveTextContent('Không thể kết nối');
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await screen.findByText('Các lớp của bạn đã kết thúc.');
  expect(classAttempts).toBe(2);
});
it('401 khi tải danh sách lớp chuyển về login', async () => {
  const normalApi = mockApi();
  const fetchMock = vi.fn(async (path: string) => path === '/api/classes'
    ? response({ error: { code: 'unauthorized' } }, 401)
    : normalApi(path));
  vi.stubGlobal('fetch', fetchMock); mount('/hoc');
  expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
});
it('đăng xuất xóa cache và chuyển login', async () => {
  const base = mockApi(); let loggedOut = false;
  const fetchMock = vi.fn(async (...args: [string, RequestInit?]) => { const [path] = args;
    if (path === '/api/auth/logout') loggedOut = true;
    if (path === '/api/auth/me' && loggedOut) return new Response(JSON.stringify({ code: 'unauthorized' }), { status: 401, headers: { 'Content-Type': 'application/json' } });
    return base(path);
  });
  sessionStorage.setItem('dutlearn:draft:u1:a1', 'Bài đang viết'); sessionStorage.setItem('other', 'giữ');
  vi.stubGlobal('fetch', fetchMock); const client = mount();
  const trigger = await screen.findByRole('button', { name: 'Nguyễn An' });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Đăng xuất' }));
  await screen.findByRole('button', { name: 'Đăng nhập' });
  expect(client.getQueryData(['me'])).toBeUndefined();
  expect(sessionStorage.getItem('dutlearn:draft:u1:a1')).toBeNull();
  expect(sessionStorage.getItem('other')).toBe('giữ');
  sessionStorage.clear();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/auth/logout', expect.objectContaining({ method: 'POST', credentials: 'include' })));
});
it('404 tiếng Việt', () => {
  vi.stubGlobal('fetch', mockApi()); mount('/khong-ton-tai');
  expect(screen.getByRole('heading', { name: 'Không tìm thấy trang' })).toBeInTheDocument();
});

it('gửi đúng thông tin đăng nhập và khóa nút khi đang chờ', async () => {
  const fetchMock = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal('fetch', fetchMock); mount('/login'); submit();
  expect(await screen.findByRole('button', { name: 'Đang đăng nhập…' })).toBeDisabled();
  expect(fetchMock).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({
    body: JSON.stringify({ email: 'an@example.test', password: 'test-password' }), credentials: 'include',
  }));
});
it('menu thu gọn có thể bật tắt và đóng sau khi chọn điều hướng', async () => {
  vi.stubGlobal('fetch', mockApi()); mount();
  const toggle = await screen.findByRole('button', { name: 'Menu' });
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  fireEvent.click(toggle); expect(toggle).toHaveAttribute('aria-expanded', 'true');
  fireEvent.click(screen.getByRole('link', { name: 'Học tập' }));
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
});
it('Escape closes the mobile menu and returns focus to its toggle', async () => {
  vi.stubGlobal('fetch', mockApi()); mount();
  const toggle = await screen.findByRole('button', { name: 'Menu' });
  fireEvent.click(toggle);
  fireEvent.keyDown(screen.getByRole('link', { name: 'Học tập' }), { key: 'Escape' });
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  expect(toggle).toHaveFocus();
});
it('người dùng thường không thấy nội dung quản trị', async () => {
  vi.stubGlobal('fetch', mockApi()); mount('/quan-tri');
  expect(await screen.findByRole('alert')).toHaveTextContent('Bạn không có quyền quản trị');
  expect(screen.queryByRole('heading', { name: 'Người dùng' })).not.toBeInTheDocument();
});
it('lớp phụ trách hiển thị dữ liệu thật từ API', async () => {
  vi.stubGlobal('fetch', mockApi(lecturer, [{ ...classSummary, role: 'lecturer' }])); mount('/giang-day');
  expect(await screen.findByRole('link', { name: /Kỹ thuật lập trình/ })).toHaveAttribute('href', '/lop/c1');
  expect(screen.getByText('KTLT-01 · Học kỳ 1, 2026–2027 · vai trò giảng viên')).toBeInTheDocument();
});

it.each([3, 2, 1, 0, 4, 5, undefined])('401 hiển thị số lần thử phù hợp: %s', async attempts => {
  vi.stubGlobal('fetch', vi.fn(async () => response({ error: { code: 'invalid_credentials', details: { attempts_remaining: attempts } } }, 401)));
  mount('/login'); submit();
  const alert = await screen.findByRole('alert');
  expect(alert).toHaveTextContent('Email hoặc mật khẩu không đúng.');
  if (attempts === 0) expect(alert).toHaveTextContent('Lần sai tiếp theo sẽ tạm khóa đăng nhập 15 phút.');
  else if (attempts !== undefined && attempts <= 3) expect(alert).toHaveTextContent(`Bạn còn ${attempts} lần thử trước khi bị tạm khóa 15 phút.`);
  else expect(alert).not.toHaveTextContent('15 phút');
  for (const name of ['Email', 'Mật khẩu']) {
    expect(screen.getByLabelText(name)).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByLabelText(name)).toHaveAttribute('aria-describedby', alert.id);
  }
});
it('429 làm tròn phút, chặn gửi lại và mở nút sau đếm ngược', async () => {
  vi.useFakeTimers();
  const fetchMock = vi.fn(async () => response({ error: { code: 'too_many_attempts', details: { retry_after_seconds: 61 } } }, 429));
  vi.stubGlobal('fetch', fetchMock); mount('/login'); submit();
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(screen.getByRole('alert')).toHaveTextContent('Bạn đã thử quá nhiều lần. Thử lại sau 2 phút.');
  const button = screen.getByRole('button', { name: 'Đăng nhập' });
  expect(button).toBeDisabled();
  fireEvent.submit(button.closest('form')!);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  act(() => { vi.advanceTimersByTime(2000); });
  expect(screen.getByRole('alert')).toHaveTextContent('Thử lại sau 1 phút.');
  act(() => { vi.advanceTimersByTime(60000); });
  expect(button).toBeEnabled();
  expect(screen.getByRole('alert')).toHaveTextContent('Bạn có thể thử đăng nhập lại.');
});
  it('hàng lớp hiển thị tên môn, mã lớp, học kỳ và dẫn tới trang lớp', async () => {
  const fetchMock = mockApi(student, [classSummary]);
  vi.stubGlobal('fetch', fetchMock); mount('/hoc');
  const row = await screen.findByRole('link', { name: /Kỹ thuật lập trình/ });
  expect(row).toHaveAttribute('href', '/lop/c1');
  expect(screen.getByText('Học kỳ 1, 2026–2027')).toBeInTheDocument();
  expect(screen.queryByText(/Tiếp tục đọc/)).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Việc cần làm' })).toBeInTheDocument();
  expect(screen.queryByText('Phản hồi mới')).not.toBeInTheDocument();
  fireEvent.click(row);
  expect(await screen.findByRole('heading', { name: 'Kỹ thuật lập trình' })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Lớp của tôi' })).toHaveAttribute('href', '/hoc');
  expect(fetchMock.mock.calls.every(([path]) => ['/api/auth/me', '/api/classes', '/api/me/continue', '/api/classes/c1/assignments', '/api/classes/c1', '/api/classes/c1/materials', '/api/me/notifications', '/api/classes/c1/announcements'].includes(path))).toBe(true);
});
it('nút tài khoản có đúng họ tên hiển thị trong tên trợ năng và mở menu', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, full_name: 'Nguyễn Văn Huy' })); mount('/hoc');
  const trigger = await screen.findByRole('button', { name: 'Nguyễn Văn Huy' });
  expect(trigger).toHaveTextContent('Nguyễn Văn Huy');
  expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
  fireEvent.keyDown(trigger, { key: 'Enter' });
  expect(await screen.findByRole('menuitem', { name: 'Đăng xuất' })).toBeInTheDocument();
});
it.each([
  [student, ['Học tập'], ['Giảng dạy', 'Quản trị']],
  [lecturer, ['Giảng dạy'], ['Học tập', 'Quản trị']],
  [{ ...student, system_role: 'admin', classes: [] } as Me, ['Quản trị'], ['Học tập', 'Giảng dạy']],
])('điều hướng chỉ có các vai trò đã cấp %#', async (me, visible, hidden) => {
  vi.stubGlobal('fetch', mockApi(me)); mount();
  for (const name of visible) expect(await screen.findByRole('link', { name })).toBeInTheDocument();
  for (const name of hidden) expect(screen.queryByRole('link', { name })).not.toBeInTheDocument();
});
it('người chưa có vai trò lớp không thấy điều hướng sinh viên hay giảng viên', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [] })); mount('/hoc');
  await screen.findByRole('heading', { name: 'Chào An' });
  for (const name of ['Học tập', 'Giảng dạy', 'Quản trị']) expect(screen.queryByRole('link', { name })).not.toBeInTheDocument();
});
it('lỗi danh sách có đường về trang chủ giảng viên', async () => {
  const fetchMock = mockApi(lecturer);
  const ok = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (path: string) => { if (path === '/api/classes') throw new TypeError('offline'); return ok(path); });
  vi.stubGlobal('fetch', fetchMock); mount('/giang-day');
  await screen.findByRole('alert');
  expect(screen.getByRole('link', { name: 'Về trang học tập' })).toHaveAttribute('href', '/giang-day');
});
it('không hiện lớp sai vai trò dù đã ghi danh lớp khác', async () => {
  vi.stubGlobal('fetch', mockApi(student, [{ ...classSummary, role: 'lecturer' }])); mount('/hoc');
  await screen.findByText('Bạn chưa được ghi danh lớp nào');
  expect(screen.queryByRole('link', { name: /Kỹ thuật lập trình/ })).not.toBeInTheDocument();
});
it('trạng thái tải lớp có thông báo trợ năng', async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/auth/me' ? response(student) : new Promise<Response>(() => {})));
  mount('/hoc');
  expect(await screen.findByText('Đang tải danh sách lớp…')).toHaveAttribute('role', 'status');
});
it('quản trị chuyển tới người dùng và có điều hướng con', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, system_role: 'admin', classes: [] })); mount('/quan-tri');
  expect(await screen.findByRole('heading', { name: 'Quản trị' })).toBeInTheDocument();
  expect(await screen.findByRole('heading', { name: 'Người dùng' })).toBeInTheDocument();
  expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/quan-tri/nguoi-dung');
  expect(screen.getByRole('link', { name: 'Người dùng' })).toHaveAttribute('aria-current', 'page');
  for (const name of ['Học phần', 'Lớp học phần']) expect(screen.getByRole('link', { name })).toBeInTheDocument();
});
it('404 có đường về trang chủ theo vai trò', async () => {
  vi.stubGlobal('fetch', mockApi(lecturer)); mount('/khong-ton-tai');
  await waitFor(() => expect(screen.getByRole('link', { name: 'Về trang chủ' })).toHaveAttribute('href', '/giang-day'));
});
it('không có email hỗ trợ thì bỏ câu liên hệ', () => {
  vi.stubEnv('VITE_SUPPORT_EMAIL', ''); vi.stubGlobal('fetch', mockApi()); mount('/login');
  expect(screen.queryByText(/Quên mật khẩu/)).not.toBeInTheDocument();
  expect(screen.queryByText(/email hỗ trợ/)).not.toBeInTheDocument();
});
it('email hỗ trợ lấy từ cấu hình', () => {
  vi.stubEnv('VITE_SUPPORT_EMAIL', 'support@example.test'); vi.stubGlobal('fetch', mockApi()); mount('/login');
  expect(screen.getByRole('link', { name: 'support@example.test' })).toHaveAttribute('href', 'mailto:support@example.test');
});

it('khách thấy trang chủ ngay, 401 không chuyển hướng và chỉ gọi auth/me', async () => {
  const fetchMock = vi.fn(async (path: string) => { expect(path).toBe('/api/auth/me'); return response({}, 401); });
  vi.stubGlobal('fetch', fetchMock); mount('/');
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Học theo lớp, từ giáo trình đến bài tập');
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  await act(async () => {});
  expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent(/^\/$/);
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/me');
});
it('trang chủ không chờ auth/me và đổi liên kết khi có phiên', async () => {
  let resolve!: (value: Response) => void;
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(done => { resolve = done; })));
  mount('/');
  expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument();
  expect(screen.getAllByRole('link', { name: 'Đăng nhập' })).toHaveLength(2);
  await act(async () => { resolve(response(student)); });
  const links = await screen.findAllByRole('link', { name: 'Vào lớp học' });
  links.forEach(link => expect(link).toHaveAttribute('href', '/hoc'));
  expect(screen.queryByRole('link', { name: 'Đăng nhập' })).not.toBeInTheDocument();
});
it('trang đăng nhập có liên kết về trang chủ', () => {
  vi.stubGlobal('fetch', mockApi()); mount('/login');
  expect(screen.getByRole('link', { name: '← Trang chủ' })).toHaveAttribute('href', '/');
});

it('nút phụ dẫn tới mục cách hoạt động', () => {
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {}))); mount('/');
  expect(screen.getByRole('link', { name: 'Xem cách hoạt động' })).toHaveAttribute('href', '#cach-hoat-dong');
  expect(document.getElementById('cach-hoat-dong')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Xem một câu trả lời mẫu' })).not.toBeInTheDocument();
});

it.each([undefined, '3', 'invalid'])('auth_busy preserves the server message and uses a short retry delay: %s', async retryAfter => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error: { code: 'auth_busy', message: 'Hệ thống đang bận, vui lòng thử lại sau ít phút.' } }), { status: 429, headers: retryAfter === undefined ? {} : { 'Retry-After': retryAfter } })));
  mount('/login'); submit();
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(screen.getByRole('alert')).toHaveTextContent('Hệ thống đang bận, vui lòng thử lại sau ít phút.');
  const button = screen.getByRole('button', { name: 'Đăng nhập' });
  expect(button).toBeDisabled();
  await act(async () => { await vi.advanceTimersByTimeAsync(retryAfter === '3' ? 2000 : 4000); });
  expect(button).toBeDisabled();
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  expect(button).toBeEnabled();
});

it('a 429 without a known code shows a generic rate-limit message and does not lock the form', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 429 })));
  mount('/login'); submit();
  expect(await screen.findByText('Có quá nhiều yêu cầu. Vui lòng thử lại sau ít phút.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Đăng nhập' })).toBeEnabled();
});

it('lớp mới ghi danh hiện ngay và làm mới thông tin tài khoản cũ', async () => {
  const added: ClassSummary = { ...classSummary, id: 'c2', code: 'KTLT-02', course_name: 'Cấu trúc dữ liệu' };
  const fresh: Me = { ...student, classes: [...student.classes, { class_id: 'c2', role: 'student' }] };
  let meCalls = 0;
  const base = mockApi(student, [classSummary, added]);
  const mock = vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return response(meCalls++ === 0 ? student : fresh);
    if (path === '/api/classes/c2/assignments') return response([]);
    return base(path);
  });
  vi.stubGlobal('fetch', mock); mount();
  expect(await screen.findByRole('link', { name: /Cấu trúc dữ liệu/ })).toHaveAttribute('href', '/lop/c2');
  await waitFor(() => expect(meCalls).toBe(2));
});

it('không tải lại tài khoản khi danh sách lớp khớp (lớp đã đóng chỉ có trong tài khoản)', async () => {
  const withClosed: Me = { ...student, classes: [...student.classes, { class_id: 'old', role: 'student' }] };
  const mock = mockApi(withClosed, [classSummary]);
  vi.stubGlobal('fetch', mock); mount();
  await screen.findByRole('link', { name: /Kỹ thuật lập trình/ });
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(mock.mock.calls.filter(([path]) => path === '/api/auth/me')).toHaveLength(1);
});

it('đổi vai trò trong lớp cũng làm mới thông tin tài khoản', async () => {
  const promoted: ClassSummary = { ...classSummary, role: 'lecturer' };
  const mock = mockApi(student, [promoted]);
  vi.stubGlobal('fetch', mock); mount('/giang-day');
  await waitFor(() => expect(mock.mock.calls.filter(([path]) => path === '/api/auth/me').length).toBeGreaterThanOrEqual(2));
});

async function refocus(mock: ReturnType<typeof vi.fn>) {
  const before = mock.mock.calls.length;
  act(() => { focusManager.setFocused(false); focusManager.setFocused(true); });
  await waitFor(() => expect(mock.mock.calls.length).toBeGreaterThan(before));
  await new Promise(resolve => setTimeout(resolve, 20));
}

it('lỗi máy chủ khi nạp lại giữ trang lớp đang mở và báo mất kết nối', async () => {
  const api = mockApi();
  vi.stubGlobal('fetch', api);
  mount('/lop/c1');
  expect(await screen.findByRole('heading', { name: 'Kỹ thuật lập trình' })).toBeInTheDocument();
  const ok = api.getMockImplementation()!;
  api.mockImplementation(async (path: string) => path === '/api/auth/me' || path === '/api/classes/c1' ? response({ error: { code: 'x', message: 'Lỗi.' } }, 503) : ok(path));
  await refocus(api);
  expect(screen.getByRole('heading', { name: 'Kỹ thuật lập trình' })).toBeInTheDocument();
  expect(await screen.findAllByText(/Mất kết nối máy chủ/)).toHaveLength(1);
  api.mockImplementation(ok); // The server is back: one retry clears both failed queries.
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await waitFor(() => expect(screen.queryByText(/Mất kết nối máy chủ/)).not.toBeInTheDocument());
  focusManager.setFocused(undefined);
});

it('lớp đã mất quyền vẫn ẩn khi lần nạp sau lỗi máy chủ', async () => {
  const api = mockApi();
  vi.stubGlobal('fetch', api);
  mount('/lop/c1');
  expect(await screen.findByRole('heading', { name: 'Kỹ thuật lập trình' })).toBeInTheDocument();
  const ok = api.getMockImplementation()!;
  api.mockImplementation(async (path: string) => path === '/api/classes/c1' ? response({ error: { code: 'not_found', message: 'Không có.' } }, 404) : ok(path));
  await refocus(api);
  expect(await screen.findByText(/Không tìm thấy lớp/)).toBeInTheDocument();
  api.mockImplementation(async (path: string) => path === '/api/classes/c1' ? response({ error: { code: 'x', message: 'Lỗi.' } }, 503) : ok(path));
  await refocus(api);
  expect(screen.queryByRole('heading', { name: 'Kỹ thuật lập trình' })).not.toBeInTheDocument();
  focusManager.setFocused(undefined);
});

it('máy chủ lỗi khi tải tài khoản lần đầu không gọi lại liên tục', async () => {
  const api = vi.fn(async (path: string) => path && response({ error: { code: 'x', message: 'Lỗi.' } }, 503));
  vi.stubGlobal('fetch', api);
  mount('/hoc');
  expect(await screen.findByText('Không thể tải tài khoản')).toBeInTheDocument();
  await new Promise(resolve => setTimeout(resolve, 200));
  expect(api.mock.calls.filter(([path]) => path === '/api/auth/me')).toHaveLength(1);
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await waitFor(() => expect(api.mock.calls.filter(([path]) => path === '/api/auth/me')).toHaveLength(2));
  await new Promise(resolve => setTimeout(resolve, 200));
  expect(api.mock.calls.filter(([path]) => path === '/api/auth/me')).toHaveLength(2);
});

const failing = (status: number) => response({ error: { code: 'x', message: 'Lỗi.' } }, status);

it('GV bị hạ thành SV: lớp lỗi khi nạp lại không giữ giao diện giảng viên', async () => {
  const draftLesson = { id: 'l9', title: 'Bài nháp bí mật', position: 0, is_published: false };
  let me: Me = lecturer;
  let classStatus = 200;
  const api = vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return response(me);
    if (path === '/api/classes/c1') return classStatus === 200 ? response({ ...classSummary, role: 'lecturer', lessons: [draftLesson] }) : failing(classStatus);
    return response([]);
  });
  vi.stubGlobal('fetch', api);
  mount('/lop/c1');
  expect(await screen.findByText('Bài nháp bí mật')).toBeInTheDocument();
  me = student; classStatus = 503;
  await refocus(api);
  await waitFor(() => expect(screen.queryByText('Bài nháp bí mật')).not.toBeInTheDocument());
  focusManager.setFocused(undefined);
});

it('sau 401 của tài khoản, lỗi máy chủ lần sau không hiện lại trang cũ', async () => {
  let meStatus = 200;
  const api = vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return meStatus === 200 ? response(student) : failing(meStatus);
    if (path === '/api/classes/c1') return response({ ...classSummary, lessons: [{ id: 'l1', title: 'Bài đã học', position: 0, is_published: true }] });
    return response([]);
  });
  vi.stubGlobal('fetch', api);
  const client = mount('/lop/c1');
  expect(await screen.findByText('Bài đã học')).toBeInTheDocument();
  meStatus = 401;
  await refocus(api);
  await waitFor(() => expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/login'));
  meStatus = 503;
  await act(async () => { await client.refetchQueries({ queryKey: ['me'] }); }); // e.g. refetched on the login page
  cleanup(); // The user goes back to the class URL.
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/lop/c1']}><App /><Path /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText('Không thể tải tài khoản')).toBeInTheDocument();
  expect(screen.queryByText('Bài đã học')).not.toBeInTheDocument();
  focusManager.setFocused(undefined);
});

it('tài khoản mới hơn báo đã bị hạ vai trò: tải lại lớp, không giữ giao diện giảng viên', async () => {
  const draftLesson = { id: 'l9', title: 'Bài nháp bí mật', position: 0, is_published: false };
  let demoted = false;
  const api = vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return response(demoted ? student : lecturer);
    if (path === '/api/classes/c1') return response(demoted ? { ...classSummary, role: 'student', lessons: [] } : { ...classSummary, role: 'lecturer', lessons: [draftLesson] });
    return response([]);
  });
  vi.stubGlobal('fetch', api);
  const client = mount('/lop/c1');
  expect(await screen.findByText('Bài nháp bí mật')).toBeInTheDocument();
  demoted = true;
  await act(async () => { await client.refetchQueries({ queryKey: ['me'] }); });
  await waitFor(() => expect(api.mock.calls.filter(([path]) => path === '/api/classes/c1').length).toBeGreaterThan(1));
  await waitFor(() => expect(screen.queryByText('Bài nháp bí mật')).not.toBeInTheDocument());
});
it('điều hướng trong ứng dụng chuyển focus tới tiêu đề trang mới và cuộn về đầu; lần tải đầu không giành focus', async () => {
  const scroll = vi.fn(); vi.stubGlobal('scrollTo', scroll);
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [...student.classes, { class_id: 'c2', role: 'lecturer' }] })); mount();
  await screen.findByRole('heading', { level: 1 });
  expect(document.body).toHaveFocus();
  const nav = screen.getByRole('link', { name: 'Giảng dạy' });
  nav.focus(); fireEvent.click(nav);
  await waitFor(() => expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/giang-day'));
  await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toHaveFocus());
  expect(nav).not.toHaveFocus();
  expect(screen.getByRole('heading', { level: 1 })).toHaveAttribute('tabindex', '-1');
  expect(scroll).toHaveBeenCalledWith(0, 0);
});
it('trang tự đặt focus trong nội dung chính thì giữ nguyên sau điều hướng', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, classes: [...student.classes, { class_id: 'c2', role: 'lecturer' }] })); mount();
  await screen.findByRole('heading', { level: 1 });
  const main = document.getElementById('main-content')!;
  const keep = document.createElement('button'); keep.textContent = 'Giữ focus'; main.append(keep);
  const nav = screen.getByRole('link', { name: 'Giảng dạy' }); nav.focus();
  // Simulates a page that focuses its own control while the route changes.
  fireEvent.click(nav); keep.focus();
  await waitFor(() => expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/giang-day'));
  expect(keep).toHaveFocus();
});
it('tiêu đề tab theo tiêu đề trang đang hiện', async () => {
  vi.stubGlobal('fetch', mockApi()); mount('/khong-co');
  await waitFor(() => expect(document.title).toBe('Không tìm thấy trang — DUTLearn'));
  cleanup(); mount('/login');
  await waitFor(() => expect(document.title).toBe('Đăng nhập — DUTLearn'));
  cleanup(); mount('/hoc');
  // The greeting heading is not a page name; the student home is named "Học tập".
  expect(await screen.findByRole('heading', { level: 1, name: 'Chào An' })).toBeInTheDocument();
  await waitFor(() => expect(document.title).toBe('Học tập — DUTLearn'));
  cleanup(); mount('/lop/c1');
  await screen.findByRole('heading', { level: 2, name: 'Bài học' });
  await waitFor(() => expect(document.title).toBe('Bài học · Kỹ thuật lập trình — DUTLearn'));
});
it('StrictMode (bản dev) cũng không giành focus ở lần tải đầu', async () => {
  vi.stubGlobal('fetch', mockApi());
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['me'], student); // As right after logging in: the shell renders main at once.
  render(<StrictMode><QueryClientProvider client={client}><MemoryRouter initialEntries={['/hoc']}><App /></MemoryRouter></QueryClientProvider></StrictMode>);
  await screen.findByRole('heading', { level: 1, name: 'Chào An' });
  expect(document.body).toHaveFocus();
});
it('chữ viết tắt trên nút tài khoản chỉ lấy từ bắt đầu bằng chữ cái', async () => {
  vi.stubGlobal('fetch', mockApi({ ...student, full_name: 'Quản trị viên (demo)' })); mount('/hoc');
  const trigger = await screen.findByRole('button', { name: 'Quản trị viên (demo)' });
  expect(trigger.querySelector('.user-initials')).toHaveTextContent(/^QV$/);
});
