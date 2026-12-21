import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Outlet, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Questions, filterQuestions, sortQuestions } from '@/pages/class/Questions';
import { AskLecturerDialog } from './AskLecturer';
import { askLecturer, draftTitle, type QuestionDetail, type QuestionSummary } from './api';

afterEach(() => vi.unstubAllGlobals());

const summary = (over: Partial<QuestionSummary>): QuestionSummary => ({
  id: 'q', class_id: 'c1', title: 'Con trỏ', status: 'open', visibility: 'class', anonymous: false, pinned: false, hidden: false,
  author_name: 'Một sinh viên', mine: false, material_id: null, material_title: null, page_index: null, votes: 0, voted: false,
  reply_count: 0, created_at: '2026-12-20T08:00:00Z', answered_at: null, ...over,
});
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });

function wrap(ui: React.ReactNode, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>);
}

describe('UX5 helpers', () => {
  it('puts pinned questions first, then the newest, and filters by words', () => {
    const items = [summary({ id: 'old', created_at: '2026-12-01T00:00:00Z' }), summary({ id: 'new', title: 'Mảng động' }), summary({ id: 'pin', pinned: true, created_at: '2026-11-01T00:00:00Z' })];
    expect(sortQuestions(items).map(q => q.id)).toEqual(['pin', 'new', 'old']);
    expect(filterQuestions(items, 'mang').map(q => q.id)).toEqual(['new']);
    expect(draftTitle(`  ${'a'.repeat(130)} `)).toHaveLength(118);
    expect(draftTitle(' Vì sao\n lỗi? ')).toBe('Vì sao lỗi?');
  });
});

describe('ask the lecturer', () => {
  it('sends a private question with the passage and the tutor answer by default', async () => {
    const fetch = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(async () => json({ ...summary({ id: 'new' }), body: '', quote: null, version_id: 'v', source_available: true, tutor_snapshot: null, replies: [], viewer: 'author' }, 201));
    vi.stubGlobal('fetch', fetch);
    wrap(<AskLecturerDialog classId="c1" versionId="v" pageLabel={i => String(i + 1)} />);
    act(() => askLecturer({ title: 'Đệ quy là gì?', quote: 'Hàm gọi lại chính nó', pageIndex: 2, tutorMessageId: 'm1' }));
    expect(await screen.findByText('Trang 3. Giảng viên của lớp sẽ nhận được câu hỏi.')).toBeInTheDocument();
    expect(screen.getByLabelText('Riêng với giảng viên')).toBeChecked();
    expect(screen.queryByLabelText(/Ẩn tên/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Gửi câu hỏi' }));
    await screen.findByRole('link', { name: 'Xem câu hỏi trong mục Hỏi đáp' });
    const [path, init] = fetch.mock.calls[0];
    expect(path).toBe('/api/classes/c1/questions');
    expect(JSON.parse(String(init?.body))).toEqual({ title: 'Đệ quy là gì?', body: '', visibility: 'private', anonymous: false, version_id: 'v', page_index: 2, quote: 'Hàm gọi lại chính nó', tutor_message_id: 'm1' });
  });
});

describe('class questions page', () => {
  const detail: QuestionDetail = {
    ...summary({ id: 'q1', title: 'Vì sao lỗi?', status: 'answered', reply_count: 1, votes: 2 }), body: 'Em chưa hiểu', quote: 'int *p;', version_id: 'v',
    source_available: false, tutor_snapshot: { content: null, sources: [{ version_id: null, material_title: null, page_index: null, page_label: null, available: false }] },
    replies: [{ id: 'r1', author_name: 'GV A', by_lecturer: true, mine: false, body: 'Vì chưa cấp phát', is_endorsed: true, created_at: '2026-12-20T09:00:00Z' }], viewer: 'student',
  };
  function page(role: 'student' | 'lecturer', path: string) {
    const fetch = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(async url => url.startsWith('/api/questions/') ? json(detail) : json([summary({ id: 'q1', title: 'Vì sao lỗi?' })]));
    vi.stubGlobal('fetch', fetch);
    const classroom = { id: 'c1', role };
    wrap(<Routes><Route path="/lop/:classId" element={<Outlet context={{ classroom, me: {} }} />}><Route path="hoi-dap" element={<Questions />} /><Route path="hoi-dap/:questionId" element={<Questions />} /></Route></Routes>, path);
    return fetch;
  }
  it('lecturers start on unanswered questions', async () => {
    const fetch = page('lecturer', '/lop/c1/hoi-dap');
    await screen.findByRole('link', { name: /Vì sao lỗi\?/ });
    expect(fetch.mock.calls[0][0]).toBe('/api/classes/c1/questions?filter=open');
    expect(screen.getByRole('button', { name: 'Chưa trả lời' })).toHaveAttribute('aria-pressed', 'true');
  });
  it('a classmate sees the answer, can follow the question, and no withdrawn source', async () => {
    const fetch = page('student', '/lop/c1/hoi-dap/q1');
    expect(await screen.findByText('Vì chưa cấp phát')).toBeInTheDocument();
    expect(screen.getByText('Đã xác nhận')).toBeInTheDocument();
    expect(screen.getByText('Nguồn không còn khả dụng.')).toBeInTheDocument();
    expect(screen.getByText(/Nội dung không còn hiển thị/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Trả lời')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Hỏi thêm')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Tôi cũng thắc mắc · 2' }));
    await waitFor(() => expect(fetch.mock.calls.some(([url, init]) => url === '/api/questions/q1/vote' && init?.method === 'POST')).toBe(true));
  });
});
