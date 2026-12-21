import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { HighlightedText, Reader, codeView, isCodePage } from './Reader';

function Location() { return <output data-testid="location">{useLocation().search}</output>; }
const outline = [{ level: 1, title: 'Chương 1', page_index: 0, page_end: 1 }, { level: 2, title: 'Mục 1.2', page_index: 1, page_end: 1 }, { level: 1, title: 'Chương 2', page_index: 2, page_end: 2 }];
function setup(entry = '/doc/v1?page=1', fail?: number, withContext = false, text = 'A😀 Nội dung trang', entries: typeof outline = []) {
  const mock = vi.fn(async (path: string) => {
    if (path.endsWith('/outline')) return new Response(JSON.stringify({ entries }));
    if (path === '/api/auth/me') return new Response(JSON.stringify({ id: 'u1', system_role: 'user', classes: [] }));
    if (path === '/api/classes') return new Response(JSON.stringify(withContext ? [{ id: 'c1', course_name: 'Kỹ thuật lập trình' }] : []));
    if (path === '/api/classes/c1/materials') return new Response(JSON.stringify([{ id: 'm1', title: 'Giáo trình C', active_version_id: 'v1' }]));
    if (path.includes('/tutor/sessions')) return new Response('[]');
    if (path === '/api/events' || path === '/api/reading-position') return new Response('{}');
    return new Response(JSON.stringify(fail ? {} : { page_index: 0, page_label: 'i', text, chunks: [] }), { status: fail ?? 200, headers: { 'X-Page-Count': '3', 'X-Material-Kind': 'text' } });
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}><Location /><Routes><Route path="/doc/:versionId" element={<Reader />} /></Routes></MemoryRouter></QueryClientProvider>);
  return { mock, client };
}
afterEach(() => vi.unstubAllGlobals());
function cleanupAll() { cleanup(); vi.unstubAllGlobals(); }

it('reflows the display while keeping source highlight offsets from the raw page', async () => {
  setup('/doc/v1?page=1&hl=12-15', undefined, false, '😀 Trong câu\nvăn này.\n\nĐoạn mới');
  await screen.findByRole('region', { name: 'Văn bản trang' });
  expect(document.querySelector('.reader-text')).toHaveTextContent('😀 Trong câu văn này.');
  expect(document.querySelector('mark')).toHaveTextContent('văn');
});

it('links to the class and shows the material title from existing lists', async () => {
  const { mock } = setup('/doc/v1?page=1', undefined, true);
  expect(await screen.findByRole('heading', { level: 1, name: 'Giáo trình C' })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Về lớp' })).toHaveAttribute('href', '/lop/c1');
  // The class name in the header is a visible way back too, not only the "D" mark.
  expect(screen.getByRole('link', { name: '← Kỹ thuật lập trình' })).toHaveAttribute('href', '/lop/c1');
  expect(mock).toHaveBeenCalledWith('/api/classes/c1/materials', expect.anything());
});

it('the scrolling document pane takes keyboard focus, with or without the tutor', async () => {
  setup('/doc/v1?page=1');
  const alone = await screen.findByRole('region', { name: 'Nội dung học liệu' });
  expect(alone).toHaveAttribute('tabindex', '0');
  alone.focus();
  expect(alone).toHaveFocus();
  cleanupAll();
  setup('/doc/v1?page=1', undefined, true);
  const pane = await screen.findByRole('tabpanel', { name: 'Học liệu', hidden: true });
  expect(pane).toHaveAttribute('tabindex', '0');
  // A tab panel cannot sit on <aside> (its implicit role is complementary).
  expect(document.getElementById('reader-pane-assistant')?.tagName).toBe('SECTION');
});

it('the table of contents marks the section being read and jumps to a heading', async () => {
  setup('/doc/v1?page=2', undefined, false, 'Nội dung', outline);
  const trigger = await screen.findByRole('button', { name: 'Mục lục' });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  const items = await screen.findAllByRole('menuitem');
  expect(items.map(item => item.textContent)).toEqual(['Chương 1tr. 1', 'Mục 1.2tr. 2', 'Chương 2tr. 3']);
  expect(items[1]).toHaveAttribute('aria-current', 'true');
  expect(items[0]).not.toHaveAttribute('aria-current');
  await waitFor(() => expect(items[1]).toHaveFocus());
  fireEvent.click(items[2]);
  await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('?page=3'));
});

it('has no table of contents button when the material has none', async () => {
  setup('/doc/v1?page=1');
  await screen.findByRole('region', { name: 'Văn bản trang' });
  expect(screen.queryByRole('button', { name: 'Mục lục' })).not.toBeInTheDocument();
});

it('links to the learning home when reader context is unavailable', async () => {
  setup('/doc/v1?page=1', 404);
  await screen.findByRole('alert');
  await waitFor(() => expect(screen.getByRole('link', { name: 'Về lớp' })).toHaveAttribute('href', '/hoc'));
});

it('đọc trang từ URL, tô sáng theo code point và không hiện trợ giảng khi chưa có ngữ cảnh', async () => {
  const { mock } = setup('/doc/v1?page=2&hl=3-6');
  expect(await screen.findByLabelText('Trang')).toHaveValue(2);
  expect(document.querySelector('mark')).toHaveTextContent('Nội');
  expect(mock).toHaveBeenCalledWith('/api/material-versions/v1/pages/1/text', expect.objectContaining({ cache: 'no-store', credentials: 'include' }));
  expect(screen.queryByRole('tablist')).not.toBeInTheDocument();
  expect(document.querySelector('.reader-assistant')).toBeNull();
});

it('nút, ô trang, phím mũi tên và lịch sử thay đổi URL, bỏ highlight khi chuyển trang', async () => {
  setup('/doc/v1?page=1&hl=0-1');
  expect(await screen.findByRole('button', { name: 'Trang trước' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
  await waitFor(() => expect(screen.getByLabelText('Trang')).toHaveValue(2));
  expect(screen.getByTestId('location')).toHaveTextContent('?page=2');
  expect(document.querySelector('mark')).toBeNull();
  fireEvent.keyDown(window, { key: 'ArrowRight' });
  await waitFor(() => expect(screen.getByLabelText('Trang')).toHaveValue(3));
  expect(screen.getByRole('button', { name: 'Trang sau' })).toBeDisabled();
  fireEvent.keyDown(window, { key: 'ArrowLeft' });
  await waitFor(() => expect(screen.getByLabelText('Trang')).toHaveValue(2));
  fireEvent.change(screen.getByLabelText('Trang'), { target: { value: '1' } });
  fireEvent.submit(screen.getByLabelText('Trang').closest('form')!);
  await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('?page=1'));
});

it('phím trong ô trang không điều hướng; văn bản không có điều khiển PDF', async () => {
  setup();
  const input = await screen.findByLabelText('Trang');
  fireEvent.keyDown(input, { key: 'ArrowRight' });
  expect(screen.getByTestId('location')).toHaveTextContent('?page=1');
  expect(screen.queryByRole('button', { name: 'Phóng to' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Thu nhỏ' })).not.toBeInTheDocument();
});

it.each([403, 404, 410])('không còn quyền %s có thông báo rõ và không lộ văn bản', async status => {
  setup('/doc/v1?page=1', status);
  expect(await screen.findByRole('alert')).toHaveTextContent('Không mở được học liệu này. Học liệu có thể đã bị thu hồi, lớp đã đóng hoặc bạn không còn quyền truy cập.');
  expect(screen.queryByText('A😀 Nội dung trang')).not.toBeInTheDocument();
});

it('thu hồi sau khi đã đọc: lỗi refetch gỡ nội dung trang cũ', async () => {
  const { client, mock } = setup();
  expect(await screen.findByText('A😀 Nội dung trang')).toBeInTheDocument();
  mock.mockImplementation(async () => new Response('{}', { status: 404 }));
  await act(async () => { await client.invalidateQueries({ queryKey: ['reader'] }); });
  expect(await screen.findByRole('alert')).toHaveTextContent('đã bị thu hồi');
  expect(screen.queryByText('A😀 Nội dung trang')).not.toBeInTheDocument();
});

it.each(['-1-3', '3-2', '0-999', 'bad'])('highlight không hợp lệ %s hiển thị văn bản an toàn', highlight => {
  const { container } = render(<HighlightedText text="<script>😀</script>" highlight={highlight} />);
  expect(container.textContent).toBe('<script>😀</script>');
  expect(container.querySelector('mark,script')).toBeNull();
});


it.each(['next', 'input', 'ArrowRight'] as const)('keeps A session and return after citation paging via %s; list paging follows B', async paging => {
  const response = (body: unknown) => new Response(JSON.stringify(body));
  let finishSource!: (value: Response) => void;
  const pageResponse = () => new Response(JSON.stringify({ text: 'Nguồn B', page_label: '1', chunks: [] }), { headers: { 'X-Page-Count': '3', 'X-Material-Kind': 'text' } });
  const citation = { id: 'cite', ordinal: 1, material_id: 'm2', material_title: 'Tài liệu B', version_id: 'v2', page_index: 0, page_label: '1', excerpt: 'Nguồn B' };
  const mock = vi.fn(async (path: string, init?: RequestInit): Promise<Response> => {
    if (path === '/api/auth/me') return response({ id: 'u1', system_role: 'user', classes: [] });
    if (path === '/api/classes') return response([{ id: 'c1' }]);
    if (path.endsWith('/materials')) return response([{ id: 'm1', title: 'Tài liệu A', active_version_id: 'v1' }, { id: 'm2', title: 'Tài liệu B', active_version_id: 'v2' }]);
    if (path.includes('/tutor/sessions?')) return response([{ id: 's1', material_id: 'm1', created_at: '2026' }, { id: 's2', material_id: 'm2', created_at: '2026' }]);
    if (path.endsWith('/s1/messages')) return response([{ id: 'a1', role: 'assistant', status: 'ok', content: 'Câu trả lời A [1]', citations: [citation] }]);
    if (path.endsWith('/s2/messages')) return response([{ id: 'a2', role: 'assistant', status: 'ok', content: 'Lịch sử B', citations: [] }]);
    if (path === '/api/citations/cite/open') return response({ version_id: 'v2', page_index: 0, char_start: 0, char_end: 5 });
    if (path.includes('/v2/pages/')) return new Promise(resolve => { finishSource = resolve; });
    if (path.includes('/pages/')) return pageResponse();
    if (path === '/api/tutor/ask') {
      expect(JSON.parse(String(init?.body))).toMatchObject({ material_id: 'm1', session_id: 's1', page_index: 1 });
      return response({ session_id: 's1', message_id: 'new', answer: 'Tiếp phiên A', status: 'ok', citations: [] });
    }
    return response({});
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/doc/v1?page=2']}><Link to="/doc/v2?page=1">Mở B từ danh sách</Link><Routes><Route path="/doc/:versionId" element={<Reader />} /></Routes></MemoryRouter></QueryClientProvider>);
  fireEvent.click((await screen.findAllByRole('button', { name: 'Nguồn 1, trang 1' }))[0]);
  await waitFor(() => expect(finishSource).toBeDefined());
  expect(screen.getByText('Câu trả lời A', { exact: false })).toBeInTheDocument();
  await act(async () => { finishSource(pageResponse()); });
  await screen.findByRole('heading', { name: 'Tài liệu B' });
  const citationLoad = finishSource;
  if (paging === 'next') fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
  else if (paging === 'input') {
    fireEvent.change(screen.getByLabelText('Trang'), { target: { value: '2' } });
    fireEvent.submit(screen.getByLabelText('Trang').closest('form')!);
  } else fireEvent.keyDown(window, { key: paging });
  await waitFor(() => expect(finishSource).not.toBe(citationLoad));
  await act(async () => { finishSource(pageResponse()); });
  await waitFor(() => expect(screen.getByLabelText('Trang')).toHaveValue(2));
  expect(document.querySelector('mark')).toBeNull();
  expect(screen.getByRole('button', { name: 'Văn bản' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByText('Câu trả lời A', { exact: false })).toBeInTheDocument();
  expect(screen.queryByText('Lịch sử B')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Về câu trả lời' }));
  fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value: 'Tiếp tục?' } });
  fireEvent.click(screen.getByRole('button', { name: 'Hỏi' }));
  await screen.findByText('Tiếp phiên A');
  fireEvent.click(screen.getByRole('button', { name: 'Về chỗ đang đọc' }));
  await screen.findByRole('heading', { name: 'Tài liệu A' });
  expect(screen.getByText('Tiếp phiên A')).toBeInTheDocument();
  expect(screen.getByLabelText('Trang')).toHaveValue(2);
  const previousLoad = finishSource;
  fireEvent.click(screen.getByRole('link', { name: 'Mở B từ danh sách' }));
  await waitFor(() => expect(finishSource).not.toBe(previousLoad));
  await act(async () => { finishSource(pageResponse()); });
  expect(await screen.findByText('Lịch sử B')).toBeInTheDocument();
  expect(screen.queryByText('Tiếp phiên A')).not.toBeInTheDocument();
  const listLoad = finishSource;
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
  await waitFor(() => expect(finishSource).not.toBe(listLoad));
  await act(async () => { finishSource(pageResponse()); });
  await waitFor(() => expect(screen.getByLabelText('Trang')).toHaveValue(2));
  expect(screen.getByText('Lịch sử B')).toBeInTheDocument();
});

it('keeps the tutor draft after a page failure and retries that page', async () => {
  const { mock } = setup('/doc/v1?page=1', undefined, true);
  await screen.findByText('A😀 Nội dung trang');
  const input = await screen.findByLabelText('Câu hỏi cho trợ giảng');
  fireEvent.change(input, { target: { value: 'Câu hỏi đang soạn' } });
  const original = mock.getMockImplementation()!;
  let pageCalls = 0;
  mock.mockImplementation(async path => {
    if (path.endsWith('/pages/1/text') && ++pageCalls === 1) return new Response('{}', { status: 500 });
    return original(path);
  });
  fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
  await screen.findByRole('alert');
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toBe(input);
  expect(input).toHaveValue('Câu hỏi đang soạn');
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await waitFor(() => expect(pageCalls).toBe(2));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(input).toHaveValue('Câu hỏi đang soạn');
});

it('trang chỉ gồm đoạn mã (tệp mã nguồn, notebook) là trang mã; trang có văn bản thì không', () => {
  const page = (kinds: string[]) => ({ page_index: 0, page_label: '1', text: 'x', chunks: kinds.map((kind, i) => ({ id: `${i}`, ordinal: i, kind, char_start: 0, char_end: 1 })) });
  expect(isCodePage(page(['code', 'code']))).toBe(true);
  expect(isCodePage(page(['text', 'code']))).toBe(false);
  expect(isCodePage(page([]))).toBe(false);
});

it('trang mã ẩn dòng rào ``` và giữ tô sáng đúng ký tự', () => {
  const text = '```cpp\nint a;\nint b;\n```\n';
  const start = text.indexOf('int b');
  expect(codeView(text, `${start}-${start + 6}`)).toEqual({ text: 'int a;\nint b;', highlight: '7-13' });
  expect(codeView(text, '0-3')).toEqual({ text: 'int a;\nint b;', highlight: null });
  expect(codeView('int x;', '0-3')).toEqual({ text: 'int x;', highlight: '0-3' });
});
