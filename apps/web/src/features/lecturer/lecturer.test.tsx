import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { waitingOf, Workbench } from './Workbench';
import { Gradebook } from './Gradebook';
import { RosterImport } from '@/pages/admin/RosterImport';

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
function mount(node: React.ReactNode, handler: (path: string, init: RequestInit) => Response) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => handler(path, init));
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return mock;
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const bench = {
  ungraded: [{ assignment_id: 'a1', title: 'Bài 1', count: 3 }], open_questions: 2, ai_drafts: 4, open_reports: 1,
  materials: [{ material_id: 'm1', title: 'Giáo trình', status: 'failed' }],
  week: { active_students: 5, students: 8, tutor_questions: 10, insufficient: 2, answered: 8, wrong_feedback: 1 },
  gaps: [{ material_id: 'm1', title: 'Giáo trình', count: 2 }],
};

it('bàn làm việc liệt kê việc cần xử lý kèm đường dẫn và tóm tắt tuần', async () => {
  mount(<Workbench classId="c1" />, () => json(bench));
  const list = await screen.findByRole('list', { name: 'Danh sách việc cần xử lý' });
  const links = within(list).getAllByRole('link');
  expect(links.map(l => l.getAttribute('href'))).toEqual(['/lop/c1/bai-tap/a1', '/lop/c1/hoi-dap', '/lop/c1/luyen-tap', '/lop/c1/luyen-tap', '/lop/c1']);
  expect(screen.getByText('3 bài nộp chưa chấm · Bài 1')).toBeInTheDocument();
  expect(screen.getByText('Học liệu xử lý lỗi · Giáo trình')).toBeInTheDocument();
  expect(screen.getByText('20%')).toBeInTheDocument();
  expect(screen.getByText('Giáo trình: 2 câu')).toBeInTheDocument();
});

it('số việc đang chờ đếm từng bài, từng câu hỏi chứ không đếm loại việc', () => {
  const data = { ...bench, materials: [], ungraded: [...bench.ungraded, { assignment_id: 'a2', title: 'Bài 2', count: 7 }] };
  expect(waitingOf(data)).toEqual({ total: 17, label: '10 bài chưa chấm · 2 câu hỏi chưa trả lời · 1 báo lỗi câu luyện tập · 4 câu AI chờ duyệt' });
  expect(waitingOf({ ...data, ungraded: [], open_questions: 0, open_reports: 0, ai_drafts: 0 })).toEqual({ total: 0, label: '' });
  expect(waitingOf(undefined).total).toBe(0);
});

it('bàn làm việc trống thì báo không có việc tồn đọng', async () => {
  mount(<Workbench classId="c1" />, () => json({ ...bench, ungraded: [], open_questions: 0, ai_drafts: 0, open_reports: 0, materials: [], gaps: [] }));
  expect(await screen.findByText(/Không có việc tồn đọng/)).toBeInTheDocument();
});

it('bảng điểm hiện điểm công bố, nháp, trạng thái và đường xuất CSV', async () => {
  mount(<Gradebook classId="c1" />, () => json({
    assignments: [{ id: 'a1', title: 'Bài 1', due_at: null, status: 'published' }],
    rows: [
      { user_id: 'u1', full_name: 'An', email: '102220108@sv1.dut.udn.vn', student_code: '102220108', cells: [{ assignment_id: 'a1', status: 'submitted', is_late: true, grade: 8, draft_grade: 9.5, version_no: 2 }], practice_attempted: 4, practice_mcq_correct_last: 3, practice_mcq_attempted: 4 },
      { user_id: 'u2', full_name: 'Bình', email: 'b@x', student_code: '', cells: [{ assignment_id: 'a1', status: 'not_submitted', is_late: false, grade: null, draft_grade: null, version_no: null }], practice_attempted: 0, practice_mcq_correct_last: 0, practice_mcq_attempted: 0 },
    ],
  }));
  expect(await screen.findByRole('link', { name: 'An, Bài 1: điểm 8, nộp muộn' })).toHaveAttribute('href', '/lop/c1/bai-tap/a1');
  expect(screen.getByText('Nháp: 9,5')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Bình, Bài 1: Chưa nộp' })).toBeInTheDocument();
  expect(screen.getByText('3/4 đúng')).toBeInTheDocument();
  const csv = screen.getByRole('link', { name: 'Xuất CSV' });
  expect(csv).toHaveAttribute('href', '/api/classes/c1/gradebook.csv');
  fireEvent.click(screen.getByLabelText('Kèm cột điểm nháp (chưa công bố)'));
  expect(csv).toHaveAttribute('href', '/api/classes/c1/gradebook.csv?include_drafts=true');
});

it('nhập CSV: xem trước, chặn khi có dòng lỗi, nhập và tải mật khẩu tạm một lần', async () => {
  const created = vi.fn(() => 'blob:x');
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  let withError = true;
  const rows = [
    { row: 2, email: 'moi@x', full_name: 'Mới', role: 'student', action: 'create_user', message: 'Tạo tài khoản và ghi danh.' },
    { row: 3, email: 'sv1@x', full_name: 'Cũ', role: 'student', action: 'enroll', message: 'Ghi danh tài khoản sẵn có.' },
  ];
  const mock = mount(<RosterImport classId="c1" />, path => {
    const dry = path.includes('dry_run=true');
    if (dry && withError) return json({ dry_run: true, rows: [...rows, { row: 4, email: 'x', full_name: '', role: null, action: 'error', message: 'Email không hợp lệ.' }], created: 1, enrolled: 1, already_member: 0, errors: 1, credentials: [] });
    if (dry) return json({ dry_run: true, rows, created: 1, enrolled: 1, already_member: 0, errors: 0, credentials: [] });
    return json({ dry_run: false, rows, created: 1, enrolled: 1, already_member: 0, errors: 0, credentials: [{ email: 'moi@x', temp_password: 'Abcdefgh2345' }] });
  });
  const input = screen.getByLabelText('Tệp CSV');
  fireEvent.change(input, { target: { files: [new File(['email,full_name\n'], 'lop.csv', { type: 'text/csv' })] } });
  fireEvent.click(screen.getByRole('button', { name: 'Xem trước' }));
  expect(await screen.findByText(/Còn 1 dòng lỗi/)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Xác nhận nhập/ })).toBeNull();
  withError = false;
  fireEvent.click(screen.getByRole('button', { name: 'Xem trước' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Xác nhận nhập 2 người' }));
  expect(await screen.findByText(/chỉ được tạo lần này/)).toBeInTheDocument();
  await waitFor(() => expect(click).toHaveBeenCalled());
  const calls = mock.mock.calls.map(([path]) => String(path));
  expect(calls.filter(p => p.includes('dry_run=false'))).toHaveLength(1);
  const blob = (created.mock.calls as unknown as [Blob][])[0][0];
  const text = await new Promise<string>(resolve => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.readAsText(blob); });
  expect(text).toContain('"moi@x","Abcdefgh2345"');
});
