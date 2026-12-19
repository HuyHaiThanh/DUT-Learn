import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { Reader } from '@/pages/Reader';
import { ContinueReadingSection } from './ReadingProgress';
import { readerContext } from './api';

function response(data: unknown, headers?: Record<string, string>) { return new Response(JSON.stringify(data), { headers }); }
function Path() { const l = useLocation(); return <output data-testid="path">{l.pathname + l.search}</output>; }
function mount(element: React.ReactNode, reader = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/doc/v1']}><Path />{reader ? <Routes><Route path="/doc/:versionId" element={element} /></Routes> : element}</MemoryRouter></QueryClientProvider>);
  return client;
}
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it.each([null, { material_id: 'm1', version_id: 'v1', page_index: 2, page_label: 'iii', material_title: 'Giáo trình C', course_name: 'KTLT', updated_at: '2026-11-17T10:00:00Z' }])('ContinueReading hiện/ẩn theo API %#', async position => {
  const mock = vi.fn(async (path: string) => path.endsWith('/outline') ? response({ entries: [] }) : response(position)); vi.stubGlobal('fetch', mock);
  mount(<ContinueReadingSection userId="u1" />);
  await waitFor(() => expect(mock.mock.calls.filter(([path]) => path === '/api/me/continue')).toHaveLength(1));
  await act(async () => {});
  if (position) {
    const link = await screen.findByRole('link', { name: /Tiếp tục đọc/ });
    expect(link).toHaveAttribute('href', '/doc/v1?page=3');
    expect(link).toHaveTextContent('Giáo trình C');
    expect(link).toHaveTextContent('Bạn dừng ở trang iii');
    expect(link).not.toHaveTextContent('câu hỏi với trợ giảng');
  } else expect(screen.queryByRole('link')).not.toBeInTheDocument();
});

function readerApi() {
  let revoked = false;
  const mock = vi.fn(async (path: string, init?: RequestInit) => {
    void init;
    if (path === '/api/auth/me') return response({ id: 'u1', system_role: 'user', classes: [] });
    if (path === '/api/classes') return response([{ id: 'c1' }]);
    if (path === '/api/classes/c1/materials') return response([{ id: 'm1', title: 'Giáo trình C', active_version_id: 'v1' }]);
    if (path.includes('/pages/')) return revoked ? new Response('{}', { status: 404 }) : response({ page_index: path.includes('/1/text') ? 1 : 0, page_label: 'i', text: 'Nội dung nguồn', chunks: [] }, { 'X-Page-Count': '3', 'X-Material-Kind': 'text' });
    if (path.includes('/tutor/sessions?')) return response([]);
    if (path === '/api/reading-position') return new Response(null, { status: 204 });
    if (path === '/api/tutor/ask') return response({ session_id: 's1', message_id: 'a1', status: 'ok', answer: 'Đây là câu trả lời [1]', limitation: null, citations: [{ id: 'cite1', ordinal: 1, material_id: 'm1', material_title: 'Giáo trình', version_id: 'v1', page_index: 1, page_label: 'ii', excerpt: 'nguồn' }] });
    if (path.includes('/citations/')) return response({ version_id: 'v1', page_index: 1, char_start: 0, char_end: 3 });
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', mock);
  return { mock, revoke: () => { revoked = true; } };
}

it('PUT debounce 1 giây, hủy trang cũ khi chuyển nhanh và không lưu khi lỗi', async () => {
  const { mock, revoke } = readerApi();
  const client = mount(<Reader />, true);
  await screen.findByRole('heading', { name: 'Trợ giảng' });
  await waitFor(() => expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument());
  vi.useFakeTimers();
  await act(async () => { vi.advanceTimersByTime(500); });
  expect(mock.mock.calls.filter(([path]) => path === '/api/reading-position')).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { vi.advanceTimersByTime(999); });
  expect(mock.mock.calls.filter(([path]) => path === '/api/reading-position')).toHaveLength(0);
  await act(async () => { vi.advanceTimersByTime(1); });
  const calls = mock.mock.calls.filter(([path]) => path === '/api/reading-position');
  expect(calls).toHaveLength(1);
  expect(JSON.parse(calls[0][1]!.body as string)).toEqual({ material_id: 'm1', version_id: 'v1', page_index: 1 });
  expect(new Headers(calls[0][1]!.headers).get('X-DUT-CSRF')).toBe('1');
  revoke();
  await act(async () => { await client.invalidateQueries({ queryKey: ['reader'] }); vi.advanceTimersByTime(0); });
  await act(async () => { vi.advanceTimersByTime(2000); });
  expect(mock.mock.calls.filter(([path]) => path === '/api/reading-position')).toHaveLength(1);
  expect(screen.queryByRole('heading', { name: 'Trợ giảng' })).not.toBeInTheDocument();
});

it('tab di động đổi chế độ và trích dẫn cùng tài liệu giữ luồng hỏi đáp, tô sáng đúng trang', async () => {
  vi.stubGlobal('innerWidth', 360);
  readerApi(); mount(<Reader />, true);
  await screen.findByRole('heading', { name: 'Trợ giảng' });
  await waitFor(() => expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole('tab', { name: 'Trợ giảng' }));
  expect(document.querySelector('.reader-document')).toHaveAttribute('data-mobile-hidden', 'true');
  fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value: 'Một câu hỏi?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Hỏi' }));
  const source = await screen.findAllByRole('button', { name: /Nguồn 1, trang/ });
  fireEvent.click(source[0]);
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/doc/v1?page=2&hl=0-3'));
  await waitFor(() => expect(document.querySelector('mark')).toHaveTextContent('Nội'));
  expect(screen.getByRole('tab', { name: 'Tài liệu' })).toHaveAttribute('aria-selected', 'true');
  expect(screen.getByText('Một câu hỏi?')).toBeInTheDocument();
  expect(screen.queryByText('Trợ giảng đã trả lời.')).not.toBeInTheDocument(); // Opening clears only the status.
  fireEvent.click(screen.getByRole('tab', { name: 'Trợ giảng' }));
  expect(document.querySelector('.reader-assistant')).toHaveAttribute('data-mobile-hidden', 'false');
  expect(screen.getByLabelText('Luồng hỏi đáp')).toHaveTextContent('Đây là câu trả lời 1 · tr.ii');
  fireEvent.click(screen.getByRole('tab', { name: 'Tài liệu' }));
  expect(document.querySelector('.reader-assistant')).toHaveAttribute('data-mobile-hidden', 'true');
  expect(document.querySelector('.reader-document')).toHaveAttribute('data-mobile-hidden', 'false');
});

it.each([true, false])('Về chỗ đang đọc sau khi giáo trình có bản mới (%s) mở bản hiện hành', async replaced => {
  let active = 'v1';
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    if (path === '/api/auth/me') return response({ id: 'u1', system_role: 'user', classes: [{ class_id: 'c1', role: 'student' }] });
    if (path === '/api/classes') return response([{ id: 'c1' }]);
    if (path === '/api/classes/c1/materials') return response([{ id: 'm1', title: 'Giáo trình C', active_version_id: active }]);
    if (path.includes('/pages/')) return path.includes('/v1/') && active !== 'v1' ? new Response('{}', { status: 404 }) : response({ page_index: 0, page_label: 'i', text: 'Nội dung nguồn', chunks: [] }, { 'X-Page-Count': '3', 'X-Material-Kind': 'text' });
    if (path.includes('/tutor/sessions?')) return response([]);
    if (path === '/api/reading-position') return new Response(null, { status: 204 });
    if (path === '/api/tutor/ask') {
      if (replaced) active = 'v2'; // The lecturer publishes v2 while the student is reading v1.
      return response({ session_id: 's1', message_id: 'a1', status: 'ok', answer: 'Trả lời [1]', limitation: null, citations: [{ id: 'cite1', ordinal: 1, material_id: 'm1', material_title: 'Giáo trình', version_id: active, page_index: 1, page_label: 'ii', excerpt: 'nguồn' }] });
    }
    if (path.includes('/citations/')) return response({ version_id: active, page_index: 1, char_start: 0, char_end: 3 });
    throw new Error(`Unexpected ${path}`);
  }));
  mount(<Reader />, true);
  await screen.findByRole('heading', { name: 'Trợ giảng' });
  await waitFor(() => expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument());
  fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value: 'Một câu hỏi?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Hỏi' }));
  fireEvent.click((await screen.findAllByRole('button', { name: /Nguồn 1, trang/ }))[0]);
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent(`/doc/${active}?page=2&hl=0-3`));
  fireEvent.click(await screen.findByRole('button', { name: 'Về chỗ đang đọc' }));
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent(replaced ? '/doc/v2?page=1' : '/doc/v1'));
  if (replaced) expect(await screen.findByText(/vừa có bản mới/)).toBeInTheDocument();
  else expect(screen.queryByText(/vừa có bản mới/)).not.toBeInTheDocument();
  expect(screen.queryByText(/Không mở được tài liệu này/)).not.toBeInTheDocument();
});

function twoMaterials(state: { active: string; hold?: Promise<void> }) {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    if (path === '/api/classes/c1/materials' && state.hold) await state.hold;
    if (path === '/api/auth/me') return response({ id: 'u1', system_role: 'user', classes: [{ class_id: 'c1', role: 'student' }] });
    if (path === '/api/classes') return response([{ id: 'c1' }]);
    if (path === '/api/classes/c1/materials') return response([{ id: 'm1', title: 'Giáo trình C', active_version_id: state.active }, { id: 'm2', title: 'Bài giảng', active_version_id: 'b1' }]);
    if (path.includes('/pages/')) return path.includes('/v1/') && state.active !== 'v1' ? new Response('{}', { status: 404 }) : response({ page_index: 0, page_label: 'i', text: 'Nội dung nguồn', chunks: [] }, { 'X-Page-Count': '3', 'X-Material-Kind': 'text' });
    if (path.includes('/tutor/sessions?')) return response([]);
    if (path === '/api/reading-position') return new Response(null, { status: 204 });
    if (path === '/api/tutor/ask') return response({ session_id: 's1', message_id: 'a1', status: 'ok', answer: 'Trả lời [1]', limitation: null, citations: [{ id: 'cite1', ordinal: 1, material_id: 'm2', material_title: 'Bài giảng', version_id: 'b1', page_index: 1, page_label: 'ii', excerpt: 'nguồn' }] });
    if (path.includes('/citations/')) return response({ version_id: 'b1', page_index: 1, char_start: 0, char_end: 3 });
    throw new Error(`Unexpected ${path}`);
  }));
}

async function askAndOpenSourceWithClient() {
  const client = mount(<Reader />, true);
  await askSteps();
  return client;
}

async function askAndOpenSource() {
  mount(<Reader />, true);
  await askSteps();
}

async function askSteps() {
  await screen.findByRole('heading', { name: 'Trợ giảng' });
  await waitFor(() => expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument());
  fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value: 'Một câu hỏi?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Hỏi' }));
  fireEvent.click((await screen.findAllByRole('button', { name: /Nguồn 1, trang/ }))[0]);
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/doc/b1?page=2&hl=0-3'));
}

it('đóng nguồn rồi mở nguồn khác vẫn về đúng tài liệu nguồn, không báo bản mới', async () => {
  twoMaterials({ active: 'v1' });
  await askAndOpenSource();
  fireEvent.click(screen.getByRole('button', { name: 'Đóng nguồn' }));
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/doc/b1?page=2'));
  fireEvent.click((await screen.findAllByRole('button', { name: /Nguồn 1, trang/ }))[0]);
  fireEvent.click(await screen.findByRole('button', { name: 'Về chỗ đang đọc' }));
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Về chỗ đang đọc' })).not.toBeInTheDocument());
  expect(screen.getByTestId('path')).toHaveTextContent('/doc/b1?page=2');
  expect(screen.queryByText(/vừa có bản mới/)).not.toBeInTheDocument();
});

it('danh sách học liệu về chậm không kéo người đọc khỏi trang đã chuyển sang', async () => {
  const state: { active: string; hold?: Promise<void> } = { active: 'v1' };
  twoMaterials(state);
  await askAndOpenSource();
  state.active = 'v2';
  let release = () => {};
  state.hold = new Promise(resolve => { release = resolve; });
  fireEvent.click(screen.getByRole('button', { name: 'Về chỗ đang đọc' }));
  fireEvent.click(screen.getByRole('button', { name: 'Về chỗ đang đọc' }));
  fireEvent.click(screen.getByRole('button', { name: 'Đóng nguồn' }));
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/doc/b1?page=2'));
  await act(async () => { release(); state.hold = undefined; await new Promise(resolve => setTimeout(resolve, 20)); });
  expect(screen.getByTestId('path')).toHaveTextContent('/doc/b1?page=2');
  expect(screen.getByTestId('path')).not.toHaveTextContent('hl=');
  expect(screen.queryByText(/vừa có bản mới/)).not.toBeInTheDocument();
});

it('trợ giảng của tài liệu đã mất quyền không còn hiện khi đang đọc tài liệu khác', async () => {
  twoMaterials({ active: 'v1' });
  const client = await askAndOpenSourceWithClient();
  const ok = (fetch as unknown as { getMockImplementation: () => (path: string) => Promise<Response> }).getMockImplementation();
  vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL) => String(input) === '/api/classes/c1/materials' ? new Response(JSON.stringify({ error: { code: 'not_found', message: 'Không tìm thấy lớp.' } }), { status: 404 }) : ok(String(input)));
  await act(async () => { await client.refetchQueries({ queryKey: ['reader-context', 'v1'] }); });
  await waitFor(() => expect(screen.queryByRole('heading', { name: 'Trợ giảng' })).not.toBeInTheDocument());
});

it('câu hỏi đang soạn còn nguyên khi quay về bản mới của giáo trình', async () => {
  const state = { active: 'v1' };
  twoMaterials(state);
  await askAndOpenSource();
  state.active = 'v2';
  fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value: 'Câu đang soạn' } });
  fireEvent.click(screen.getByRole('button', { name: 'Về chỗ đang đọc' }));
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/doc/v2?page=1'));
  expect(await screen.findByText(/vừa có bản mới/)).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('Câu đang soạn'));
});

it.each([404, 500])('ngữ cảnh reader vẫn tìm được khi lớp khác lỗi %s', async status => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    if (path === '/api/classes') return response([{ id: 'c0', code: 'B' }, { id: 'c1', code: 'A' }]);
    if (path === '/api/classes/c0/materials') return new Response(JSON.stringify({ error: { message: 'Lỗi' } }), { status });
    return response([{ id: 'm1', title: 'Giáo trình C', active_version_id: 'v1' }]);
  }));
  expect(await readerContext('v1', new AbortController().signal)).toMatchObject({ class_id: 'c1', material_id: 'm1' });
});
it('ngữ cảnh reader báo lỗi khi không tìm thấy mà có lớp lỗi, trả null khi mọi lớp đều trả lời', async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    if (path === '/api/classes') return response([{ id: 'c0' }, { id: 'c1' }]);
    if (path === '/api/classes/c0/materials') return new Response(JSON.stringify({ error: { message: 'Lỗi' } }), { status: 500 });
    return response([]);
  }));
  await expect(readerContext('v1', new AbortController().signal)).rejects.toBeTruthy();
  vi.stubGlobal('fetch', vi.fn(async (path: string) => response(path === '/api/classes' ? [{ id: 'c0' }] : [])));
  expect(await readerContext('v1', new AbortController().signal)).toBeNull();
});
it('ngữ cảnh reader tìm cả version của giảng viên qua API hiện có', async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => response(path === '/api/classes' ? [{ id: 'c1' }] : [{ id: 'm1', title: 'Giáo trình C', active_version_id: null, versions: [{ id: 'draft' }] }])));
  expect(await readerContext('draft', new AbortController().signal)).toEqual({ class_id: 'c1', material_id: 'm1', material_title: 'Giáo trình C' });
});

it('the continue-reading card names the section of the material where the student stopped', async () => {
  const position = { material_id: 'm1', version_id: 'v1', page_index: 111, page_label: '112', material_title: 'Giáo trình C', course_name: 'KTLT', updated_at: '2026-11-17T10:00:00Z' };
  const entries = [{ level: 1, title: 'Chương IV. Mảng', page_index: 61, page_end: 97 }, { level: 1, title: 'Chương V. Chương trình con', page_index: 98, page_end: 130 }, { level: 2, title: 'Truyền tham số', page_index: 105, page_end: 115 }, { level: 3, title: 'Ví dụ', page_index: 110, page_end: 112 }];
  const mock = vi.fn(async (path: string) => path === '/api/material-versions/v1/outline' ? response({ entries }) : response(position)); vi.stubGlobal('fetch', mock);
  mount(<ContinueReadingSection userId="u1" />);
  const link = await screen.findByRole('link', { name: /Tiếp tục đọc/ });
  await waitFor(() => expect(link).toHaveTextContent('Truyền tham số'));
  expect(link).not.toHaveTextContent('Chương IV');
  expect(link).not.toHaveTextContent('Ví dụ');
});
