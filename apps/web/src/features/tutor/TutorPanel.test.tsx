import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { TutorPanel } from './TutorPanel';
import type { Answer, Citation } from './api';

const citation: Citation = { id: 'cite1', ordinal: 1, material_id: 'm1', material_title: 'Giáo trình C', version_id: 'v1', page_index: 1, page_label: 'ii', excerpt: 'Một đoạn nguồn.' };
const answer: Answer = { model: 'test-model', session_id: 's1', message_id: 'a1', status: 'ok', answer: 'Giải thích [1]. [9]\n```c\n#include <stdio.h>\na[i] = x < y && y > 0; // [1]\n```\n`[1]` a[1]', citations: [citation], limitation: null };
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function Path() { const location = useLocation(); return <output data-testid="path">{location.pathname + location.search}</output>; }
function setup(options: { ask?: () => Promise<Response>; open?: () => Promise<Response>; sessions?: unknown[]; messages?: unknown[] } = {}) {
  let messageNumber = 0;
  const fetchMock = vi.fn(async (path: string, init?: RequestInit): Promise<Response> => {
    void init;
    if (path.includes('/messages')) return response(options.messages ?? []);
    if (path.includes('/tutor/sessions?')) return response(options.sessions ?? []);
    if (path === '/api/tutor/ask') return options.ask ? options.ask() : response({ ...answer, message_id: `a${++messageNumber}` });
    if (path.includes('/citations/')) return options.open ? options.open() : response({ version_id: 'v1', page_index: 1, char_start: 4, char_end: 20 });
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  const view = render(<MemoryRouter initialEntries={['/doc/v1']}><Path /><TutorPanel context={{ class_id: 'c1', material_id: 'm1' }} pageIndex={2} /></MemoryRouter>);
  return { fetchMock, ...view };
}
async function ready() { await waitFor(() => expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument()); }
function type(value = 'Giải thích vòng lặp?') { fireEvent.change(screen.getByLabelText('Câu hỏi cho trợ giảng'), { target: { value } }); }
function submit() { fireEvent.click(screen.getByRole('button', { name: 'Hỏi' })); }
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); vi.restoreAllMocks(); });

it('labels a new hint using the submitted mode while the selected mode changes', async () => {
  let resolve!: (value: Response) => void;
  setup({ ask: () => new Promise(r => { resolve = r; }) }); await ready();
  fireEvent.click(screen.getByRole('button', { name: 'Dẫn dắt từng bước' }));
  type(); submit();
  fireEvent.click(screen.getByRole('button', { name: 'Trả lời' }));
  await act(async () => { resolve(response(answer)); });
  expect(screen.getByText('Trợ giảng · Gợi ý')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Trả lời' })).toHaveAttribute('aria-pressed', 'true');
});

it('sends quick questions about the open page only, and typed questions without a focus', async () => {
  const { fetchMock } = setup(); await ready();
  fireEvent.click(screen.getByRole('button', { name: 'Tóm tắt ý chính' }));
  await screen.findByText('Trợ giảng');
  type(); submit();
  await waitFor(() => expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(2));
  const [quick, typed] = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask').map(([, init]) => JSON.parse(init!.body as string) as Record<string, unknown>);
  expect(quick).toMatchObject({ focus: 'page', page_index: 2, material_id: 'm1' });
  expect(typed).not.toHaveProperty('focus');
});

it('answers a greeting locally and keeps the quick questions', async () => {
  const { fetchMock } = setup(); await ready();
  type('chào bạn'); submit();
  expect(await screen.findByText(/Chào bạn! Mình trả lời/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(0);
  expect(screen.getByRole('button', { name: 'Giải thích trang này' })).toBeInTheDocument();
});

it('offers the open page after a refusal, once, and shows how an unaccented question was read', async () => {
  const { fetchMock } = setup({ ask: async () => response({ ...answer, status: 'insufficient_evidence', citations: [], understood_as: 'Ngăn xếp là gì' }) }); await ready();
  type('ngan xep la gi'); submit();
  expect(await screen.findByText('Đã hiểu là: “Ngăn xếp là gì”')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Hỏi theo trang đang đọc' }));
  await waitFor(() => expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(2));
  const second = JSON.parse(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')[1][1]!.body as string) as Record<string, unknown>;
  expect(second).toMatchObject({ question: 'ngan xep la gi', focus: 'page', page_index: 2 });
  await waitFor(() => expect(screen.getAllByText('Học liệu chưa đủ căn cứ')).toHaveLength(2));
  expect(screen.queryByRole('button', { name: 'Hỏi theo trang đang đọc' })).not.toBeInTheDocument();
});

it('labels saved hints and defaults the local mode to answer', async () => {
  setup({ sessions: [{ id: 's1', material_id: 'm1', created_at: '2026-12-01' }], messages: [{ id: 'a0', role: 'assistant', mode: 'hint', content: 'Gợi ý cũ', status: 'ok', citations: [] }] });
  expect(await screen.findByText('Trợ giảng · Gợi ý')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Trả lời' })).toHaveAttribute('aria-pressed', 'true');
});

it('keeps the original hint mode for a retry after the selected mode changes', async () => {
  let calls = 0;
  const { fetchMock } = setup({ ask: async () => ++calls === 1 ? response({ error: { code: 'llm_busy' } }, 429) : response(answer) });
  await ready();
  fireEvent.click(screen.getByRole('button', { name: 'Dẫn dắt từng bước' }));
  type(); submit(); await screen.findByRole('alert');
  fireEvent.click(screen.getByRole('button', { name: 'Trả lời' }));
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  expect(await screen.findByText('Trợ giảng · Gợi ý')).toBeInTheDocument();
  const requests = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask');
  expect(requests[0][1]!.body).toBe(requests[1][1]!.body);
});

it('keeps the composer accessible, on two initial rows, and grows only up to six rows', async () => {
  setup(); await ready();
  const input = screen.getByLabelText<HTMLTextAreaElement>('Câu hỏi cho trợ giảng');
  expect(input).toHaveAttribute('rows', '2');
  expect(document.querySelector(`label[for="${input.id}"]`)).toHaveClass('sr-only');
  expect(screen.getByText('0/2000')).toHaveTextContent('0/2000');
  expect(screen.getByRole('button', { name: 'Hỏi' }).parentElement).toHaveTextContent('0/2000 · Enter để gửi, Shift+Enter để xuống dòng · Mỗi câu được trả lời độc lập');
  input.style.lineHeight = '20px'; input.style.padding = '0px'; input.style.borderWidth = '0px';
  let height = 80;
  Object.defineProperty(input, 'scrollHeight', { configurable: true, get: () => height });
  type('Hai dòng và thêm một dòng');
  expect(input.style.height).toBe('80px');
  height = 500; type('Câu hỏi dài hơn');
  expect(input.style.height).toBe('120px');
  expect(input.style.overflowY).toBe('auto');
  height = 40; type('Ngắn');
  expect(input.style.height).toBe('40px');
  expect(input.style.overflowY).toBe('hidden');
});

it.each([100, 700])('scrolls to the question/waiting card, then to the top of a %spx answer', async answerHeight => {
  let resolve!: (response: Response) => void;
  setup({ ask: () => new Promise(r => { resolve = r; }) }); await ready();
  const list = screen.getByLabelText('Luồng hỏi đáp');
  list.style.padding = '0px';
  Object.defineProperty(list, 'clientHeight', { configurable: true, value: 400 });
  Object.defineProperty(list, 'scrollHeight', { configurable: true, value: 1000 });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const isAnswer = this.dataset.lastAnswer === 'true';
    const top = isAnswer ? 600 - list.scrollTop : 100;
    return { top, bottom: top + (isAnswer ? answerHeight : 400), left: 0, right: 400, width: 400, height: isAnswer ? answerHeight : 400, x: 0, y: top, toJSON: () => ({}) };
  });
  type(); submit();
  expect(list.scrollTop).toBe(1000);
  expect(within(list).getByText('Đang tìm trong học liệu và soạn câu trả lời…')).toBeInTheDocument();
  await act(async () => { resolve(response(answer)); });
  expect(list.scrollTop).toBe(500);
  expect(list.querySelector<HTMLElement>('.tutor-scroll-space')?.style.height).toBe(`${Math.max(0, 400 - answerHeight)}px`);
  const announcement = screen.getByText('Trợ giảng đã trả lời.');
  expect(announcement).toHaveClass('sr-only');
  expect(announcement).toHaveAttribute('aria-live', 'polite');
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('');
});

it('nút và Enter gửi đúng dữ liệu, Shift+Enter xuống dòng, giữ session và mode', async () => {
  const { fetchMock } = setup(); await ready(); type();
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter', shiftKey: true });
  // Composing a word with an input method: Enter only confirms the word.
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter', isComposing: true });
  expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(0);
  submit();
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('');
  await screen.findByText('Trợ giảng đã trả lời.');
  let requests = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask');
  expect(JSON.parse(requests[0][1]!.body as string)).toEqual({ class_id: 'c1', material_id: 'm1', page_index: 2, question: 'Giải thích vòng lặp?', mode: 'answer', session_id: null });
  expect(new Headers(requests[0][1]!.headers).get('X-DUT-CSRF')).toBe('1');
  type('Hướng dẫn vòng lặp');
  fireEvent.click(screen.getByRole('button', { name: 'Dẫn dắt từng bước' }));
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter' });
  await waitFor(() => expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(2));
  requests = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask');
  expect(JSON.parse(requests[1][1]!.body as string)).toMatchObject({ mode: 'hint', session_id: 's1' });
});

it('khóa gửi trùng, hiện câu hỏi ngay, chờ 3 giây và hủy abort bỏ kết quả muộn', async () => {
  let resolve!: (value: Response) => void;
  const { fetchMock } = setup({ ask: () => new Promise(r => { resolve = r; }) });
  await ready(); vi.useFakeTimers(); type(); submit();
  expect(within(screen.getByLabelText('Luồng hỏi đáp')).getByText('Giải thích vòng lặp?')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Hỏi' })).toBeDisabled();
  // Announced once through the polite status region; the visible waiting text is not live.
  expect(screen.getAllByText('Đang tìm trong học liệu và soạn câu trả lời…').map(e => e.closest('[aria-live]')?.getAttribute('aria-live'))).toEqual([undefined, 'polite']);
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter', ctrlKey: true });
  expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(1);
  await act(async () => { vi.advanceTimersByTime(3000); });
  expect(screen.getByText(/Đã chờ 3 giây/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Hủy chờ' }));
  const call = fetchMock.mock.calls.find(([path]) => path === '/api/tutor/ask')!;
  expect(call[1]!.signal!.aborted).toBe(true);
  await act(async () => { resolve(response(answer)); });
  expect(screen.queryByText('Trợ giảng đã trả lời.')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('Giải thích vòng lặp?');
});

it.each(['v1', 'v2'])('trích dẫn mở %s đúng URL, chỉ marker hợp lệ ngoài code là nút', async versionId => {
  const { fetchMock, container } = setup({ open: async () => response({ version_id: versionId, page_index: 4, char_start: 2, char_end: 18 }) });
  await ready(); type(); submit();
  const buttons = await screen.findAllByRole('button', { name: 'Nguồn 1, trang ii' });
  expect(buttons).toHaveLength(2); // Inline marker + source list.
  expect(screen.queryByRole('button', { name: /Nguồn 9, trang/ })).not.toBeInTheDocument();
  expect(container.querySelector('pre code')!.textContent).toContain('#include <stdio.h>\na[i] = x < y && y > 0; // [1]');
  expect(container.querySelector('pre code button')).toBeNull();
  expect(container.querySelector('script')).toBeNull();
  fireEvent.click(buttons[0]);
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent(`/doc/${versionId}?page=5&hl=2-18`));
  expect(fetchMock).toHaveBeenCalledWith('/api/citations/cite1/open', expect.objectContaining({ credentials: 'include', cache: 'no-store' }));
});

it('thiếu căn cứ là thông báo trung tính, limitation hiển thị và focus giữ ở ô hỏi', async () => {
  setup({ ask: async () => response({ ...answer, status: 'insufficient_evidence', answer: 'Chưa đủ căn cứ.', citations: [], limitation: 'Hãy kiểm tra với giảng viên.' }) });
  await ready(); type(); screen.getByLabelText('Câu hỏi cho trợ giảng').focus();
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter', ctrlKey: true });
  expect(await screen.findByText('Chưa đủ căn cứ.')).toBeInTheDocument();
  expect(screen.getByText('Chưa đủ căn cứ.').closest('.tutor-neutral')).not.toBeNull();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getByText('Hãy kiểm tra với giảng viên.')).toBeInTheDocument();
  // The server text already says what to do next; the panel does not repeat it (RV57).
  expect(screen.getByText('Chưa đủ căn cứ.').closest('.tutor-neutral')?.querySelectorAll('p')).toHaveLength(0);
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveFocus();
  // Refused is still an answer: the question stays in the thread, the box is free for the next one.
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('');
});

it.each([
  [404, 'Học liệu hoặc lớp này không còn hiệu lực với bạn (có thể vừa bị thu hồi). Hãy quay lại trang lớp.'],
  [409, 'Học liệu vừa được thay đổi, hãy hỏi lại.'],
  [429, 'Trợ giảng đang bận, vui lòng thử lại sau ít phút.'],
  [503, 'Trợ giảng tạm thời không sẵn sàng.'],
  [504, 'Trợ giảng phản hồi quá lâu, hãy thử lại.'],
  [0, 'Không kết nối được máy chủ.'],
] as const)('lỗi %s giữ câu hỏi, retry đúng payload dù ô hỏi đã thay đổi', async (status, text) => {
  let count = 0;
  const { fetchMock } = setup({ ask: async () => { if (count++ > 0) return response(answer); if (!status) throw new TypeError('network'); return response({ error: { code: status === 409 ? 'source_changed' : 'error' } }, status); } });
  await ready(); type(); submit();
  expect(await screen.findByRole('alert')).toHaveTextContent(text);
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('Giải thích vòng lặp?');
  type('Câu hỏi khác'); fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await screen.findByText('Trợ giảng đã trả lời.');
  const calls = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask');
  expect(calls[0][1]!.body).toBe(calls[1][1]!.body);
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('Câu hỏi khác');
});

it('410 mở nguồn có thông báo tại chỗ', async () => {
  setup({ open: async () => response({}, 410) }); await ready(); type(); submit();
  fireEvent.click((await screen.findAllByRole('button', { name: /Nguồn 1, trang/ }))[0]);
  await waitFor(() => expect(screen.getByRole('region', { name: 'Trợ giảng' })).toHaveTextContent('Nguồn này đã bị thu hồi hoặc thay thế.'));
  expect(screen.getByTestId('path')).toHaveTextContent('/doc/v1');
});

it('lịch sử chọn session mới nhất đúng material, source_withdrawn ẩn nội dung và nguồn; session mới null', async () => {
  const { fetchMock } = setup({ sessions: [{ id: 'wrong', material_id: 'm2', created_at: '2026-11-18' }, { id: 'old', material_id: 'm1', created_at: '2026-11-01' }, { id: 'recent', material_id: 'm1', created_at: '2026-11-17' }], messages: [{ id: 'a0', role: 'assistant', content: 'Không được lộ', status: 'source_withdrawn', notice: 'Nguồn của câu trả lời đã bị thu hồi.', citations: [citation] }] });
  expect(await screen.findByText('Nguồn của câu trả lời đã bị thu hồi.')).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith('/api/tutor/sessions/recent/messages', expect.anything());
  expect(screen.queryByText('Không được lộ')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Nguồn/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Cuộc hỏi đáp mới' })); type(); submit();
  await screen.findByText('Trợ giảng đã trả lời.');
  const call = fetchMock.mock.calls.find(([path]) => path === '/api/tutor/ask')!;
  expect(JSON.parse(call[1]!.body as string).session_id).toBeNull();
});

it('ô hỏi trống sau câu bị từ chối và cuộc hỏi đáp mới giữ bản nháp chưa gửi', async () => {
  setup({ ask: async () => response({ ...answer, status: 'insufficient_evidence', answer: 'Chưa đủ căn cứ.', citations: [] }) }); await ready(); type(); submit();
  await screen.findByText('Chưa đủ căn cứ.');
  const box = screen.getByLabelText('Câu hỏi cho trợ giảng');
  expect(box).toHaveValue('');
  fireEvent.change(box, { target: { value: 'Bản nháp chưa gửi' } });
  fireEvent.click(screen.getByRole('button', { name: 'Cuộc hỏi đáp mới' }));
  expect(box).toHaveValue('Bản nháp chưa gửi');
});

it('chặn câu hỏi rỗng hoặc quá 2000 ký tự cả nút và Ctrl+Enter', async () => {
  const { fetchMock } = setup(); await ready();
  expect(screen.getByRole('button', { name: 'Hỏi' })).toBeDisabled();
  type('x'.repeat(2001));
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveAttribute('aria-invalid', 'true');
  expect(screen.getByRole('button', { name: 'Hỏi' })).toBeDisabled();
  fireEvent.keyDown(screen.getByLabelText('Câu hỏi cho trợ giảng'), { key: 'Enter', ctrlKey: true });
  expect(fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask')).toHaveLength(0);
});

it('401 khi hỏi chuyển tới login', async () => {
  setup({ ask: async () => response({}, 401) }); await ready(); type(); submit();
  await waitFor(() => expect(screen.getByTestId('path')).toHaveTextContent('/login'));
});

it('lịch sử đang tải có thể bắt đầu mới và bỏ kết quả lịch sử muộn', async () => {
  let resolve!: (value: Response) => void;
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(r => { resolve = r; })));
  render(<MemoryRouter><TutorPanel context={{ class_id: 'c1', material_id: 'm1' }} pageIndex={0} /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Cuộc hỏi đáp mới' }));
  await act(async () => { resolve(response([{ id: 'old', material_id: 'm1', created_at: '2026' }])); });
  expect(screen.queryByText('Đang tải lịch sử…')).not.toBeInTheDocument();
  expect(within(screen.getByRole('region', { name: 'Trợ giảng' })).getByLabelText('Câu hỏi cho trợ giảng')).toBeInTheDocument();
});

it.each(['ok', 'insufficient_evidence'])('hiện model từ lịch sử và câu trả lời mới: %s', async status => {
  setup({ sessions: [{ id: 's1', material_id: 'm1', created_at: '2026-11-22' }], messages: [{ id: 'a0', role: 'assistant', content: 'Cũ', status, model: 'saved-model', citations: [] }], ask: async () => response({ ...answer, status }) });
  expect(await screen.findByText('Mô hình: saved-model')).toBeInTheDocument();
  type(); submit();
  expect(await screen.findByText('Mô hình: test-model')).toBeInTheDocument();
});
it.each([undefined, null, ''])('không đoán model khi thiếu: %s', async model => {
  setup({ sessions: [{ id: 's1', material_id: 'm1', created_at: '2026-11-22' }], messages: [{ id: 'a0', role: 'assistant', content: 'Cũ', status: 'ok', model, citations: [] }] });
  await ready();
  expect(screen.queryByText(/Mô hình:/)).not.toBeInTheDocument();
});


it.each([410, 404, 409])('hides stale answers before history completes after %s', async status => {
  let reload!: (value: Response) => void;
  let historyCalls = 0;
  const { fetchMock } = setup({
    sessions: [{ id: 's1', material_id: 'm1', created_at: '2026-12-01' }],
    messages: [{ id: 'a0', role: 'assistant', content: 'Nội dung cũ [1]', status: 'ok', citations: [citation] }],
    ask: async () => response({ error: { code: 'source_changed' } }, status),
    open: async () => response({ error: { code: 'source_revoked' } }, status),
  });
  await screen.findByText('Một đoạn nguồn.');
  const original = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (path, init) => {
    if (path.includes('/messages')) { historyCalls++; return new Promise<Response>(resolve => { reload = resolve; }); }
    return original(path, init);
  });
  if (status === 410) fireEvent.click(screen.getAllByRole('button', { name: /Nguồn 1, trang/ })[0]);
  else { type(); submit(); }
  await waitFor(() => expect(historyCalls).toBe(1));
  expect(screen.queryByText('Nội dung cũ', { exact: false })).not.toBeInTheDocument();
  expect(screen.queryByText('Một đoạn nguồn.')).not.toBeInTheDocument();
  await act(async () => { reload(response([{ id: 'a0', role: 'assistant', content: null, status: 'source_withdrawn', notice: 'Nguồn đã thu hồi.', citations: [] }])); });
  expect(await screen.findByText('Nguồn đã thu hồi.')).toBeInTheDocument();
});


it('does not render a late ask response after a citation confirmed revocation', async () => {
  let finishAsk!: (value: Response) => void;
  const { fetchMock } = setup({
    sessions: [{ id: 's1', material_id: 'm1', created_at: '2026-12-01' }],
    messages: [{ id: 'a0', role: 'assistant', content: 'Cũ [1]', status: 'ok', citations: [citation] }],
    ask: () => new Promise(resolve => { finishAsk = resolve; }),
    open: async () => response({ error: { code: 'source_revoked' } }, 410),
  });
  await screen.findByText('Một đoạn nguồn.');
  const original = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (path, init) => path.includes('/messages')
    ? response([{ id: 'a0', role: 'assistant', content: null, status: 'source_withdrawn', citations: [] }])
    : original(path, init));
  type(); submit();
  fireEvent.click(screen.getAllByRole('button', { name: /Nguồn 1, trang/ })[0]);
  await waitFor(() => expect(screen.queryByText('Một đoạn nguồn.')).not.toBeInTheDocument());
  const askCall = fetchMock.mock.calls.find(([path]) => path === '/api/tutor/ask')!;
  expect(askCall[1]?.signal?.aborted).toBe(true);
  await act(async () => { finishAsk(response({ ...answer, answer: 'Kết quả muộn phải ẩn' })); });
  expect(screen.queryByText('Kết quả muộn phải ẩn')).not.toBeInTheDocument();
});


it('shows embedding unavailable and retries the original question', async () => {
  let calls = 0;
  const { fetchMock } = setup({ ask: async () => ++calls === 1 ? response({ error: { code: 'embedding_unavailable' } }, 503) : response(answer) });
  await ready(); type(); submit();
  expect(await screen.findByRole('alert')).toHaveTextContent('Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau.');
  fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  const requests = fetchMock.mock.calls.filter(([path]) => path === '/api/tutor/ask');
  expect(requests).toHaveLength(2);
  expect(requests[1][1]?.body).toBe(requests[0][1]?.body);
});

it('shows reranker unavailable as its own message', async () => {
  setup({ ask: async () => response({ error: { code: 'reranker_unavailable' } }, 503) });
  await ready(); type(); submit();
  expect(await screen.findByRole('alert')).toHaveTextContent('Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau.');
});

it('keeps live region text stable while the waiting counter advances', async () => {
  setup({ ask: () => new Promise<Response>(() => {}) }); await ready();
  vi.useFakeTimers(); type(); submit();
  await act(async () => { await vi.advanceTimersByTimeAsync(10); });
  const regions = Array.from(document.querySelectorAll('[aria-live]'));
  const text = regions.map(region => region.textContent);
  expect(text.join(' ')).toContain('Đang tìm trong học liệu và soạn câu trả lời…');
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(screen.getByText('Đã chờ 3 giây')).toBeInTheDocument();
  expect(regions.map(region => region.textContent)).toEqual(text);
});

it('câu hỏi đang soạn còn khi khung trợ giảng bị gỡ rồi hiện lại, và xóa sau khi hỏi xong', async () => {
  const { unmount } = setup();
  unmount();
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.includes('/tutor/sessions?') ? response([]) : path === '/api/tutor/ask' ? response({ ...answer, message_id: 'a-draft' }) : response([])));
  const panel = () => <MemoryRouter><TutorPanel context={{ class_id: 'c1', material_id: 'm1' }} pageIndex={0} userId="u1" /></MemoryRouter>;
  const first = render(panel());
  await ready();
  type('Câu đang soạn dở');
  expect(sessionStorage.getItem('dutlearn:draft:u1:tutor:m1')).toBe('Câu đang soạn dở');
  first.unmount();
  render(panel());
  await ready();
  expect(screen.getByLabelText('Câu hỏi cho trợ giảng')).toHaveValue('Câu đang soạn dở');
  submit();
  await waitFor(() => expect(sessionStorage.getItem('dutlearn:draft:u1:tutor:m1')).toBeNull());
  sessionStorage.clear();
});

it('đổi sang phiên bản mới của cùng học liệu thì tải lại lịch sử, câu trả lời theo bản cũ hiện là đã thu hồi', async () => {
  let withdrawn = false;
  const fetchMock = vi.fn(async (path: string): Promise<Response> => {
    if (path.includes('/messages')) return response([withdrawn
      ? { id: 'a0', role: 'assistant', content: null, status: 'source_withdrawn', citations: [] }
      : { id: 'a0', role: 'assistant', content: 'Theo bản cũ', status: 'ok', citations: [] }]);
    if (path.includes('/tutor/sessions?')) return response([{ id: 's1', material_id: 'm1', created_at: '2026-12-01' }]);
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  const panel = (versionId: string) => <MemoryRouter initialEntries={['/doc/v1']}><TutorPanel context={{ class_id: 'c1', material_id: 'm1' }} pageIndex={0} versionId={versionId} /></MemoryRouter>;
  const view = render(panel('v1'));
  expect(await screen.findByText('Theo bản cũ')).toBeInTheDocument();
  withdrawn = true; // The lecturer published v2; v1 is superseded.
  view.rerender(panel('v2'));
  await waitFor(() => expect(screen.queryByText('Theo bản cũ')).not.toBeInTheDocument());
  await ready();
  expect(fetchMock.mock.calls.filter(([path]) => String(path).includes('/messages'))).toHaveLength(2);
});

it('numbers sources in the order the answer cites them, not by retrieval rank', async () => {
  const second = { ...citation, id: 'cite2', ordinal: 2, page_index: 106, page_label: '107', excerpt: 'Tham trị.' };
  const first = { ...citation, page_index: 146, page_label: '147', excerpt: 'Con trỏ.' };
  setup({ ask: async () => response({ ...answer, answer: 'Tham trị [2]. Con trỏ [1]. Lại tham trị [2].', citations: [first, second] }) });
  await ready(); type(); submit();
  const chips = await screen.findAllByRole('button', { name: /^Nguồn \d, trang/ });
  expect(chips.map(chip => chip.textContent)).toEqual(['1 · tr.107Nguồn 1, trang 107', '2 · tr.147Nguồn 2, trang 147', '1 · tr.107Nguồn 1, trang 107', '1 · tr.107Nguồn 1, trang 107', '2 · tr.147Nguồn 2, trang 147']);
  const sources = within(screen.getByRole('list', { name: 'Nguồn trích dẫn' })).getAllByRole('listitem');
  expect(sources.map(item => item.querySelector('p')?.textContent)).toEqual(['Tham trị.', 'Con trỏ.']);
});

it('a source named in prose becomes its chip (RV88)', async () => {
  const second = { ...citation, id: 'cite2', ordinal: 2, page_index: 109, page_label: '110', excerpt: 'Giai thừa.' };
  setup({ ask: async () => response({ ...answer, answer: 'Xem ví dụ trong nguồn số 2 chưa? [2] Nguồn 2 có hàm `nguồn 2`. Nguồn 7 không có.', citations: [citation, second] }) });
  await ready(); type(); submit();
  const article = (await screen.findAllByRole('button', { name: /^Nguồn 1, trang 110/ }))[0].closest('article');
  expect(article).toHaveTextContent(/trong học liệu 1 · tr\.110.* chưa\?/);
  expect(article).not.toHaveTextContent('nguồn số');
  expect(article).toHaveTextContent(/Học liệu 1 · tr\.110.* có hàm nguồn 2\./);
  expect(article).toHaveTextContent('Nguồn 7 không có.');
});

it('a source card names a media placeholder instead of showing it', async () => {
  setup({ ask: async () => response({ ...answer, citations: [{ ...citation, excerpt: 'Kết quả: ***SORRY, THIS MEDIA TYPE IS NOT SUPPORTED.*** Giải thích.' }] }) });
  await ready(); type(); submit();
  const sources = await screen.findByRole('list', { name: 'Nguồn trích dẫn' });
  expect(sources).toHaveTextContent('Kết quả: [hình minh họa] Giải thích.');
  expect(sources).not.toHaveTextContent('SORRY');
});

it('array syntax does not change the source numbers, and a cut-off placeholder is named too', async () => {
  const second = { ...citation, id: 'cite2', ordinal: 2, page_index: 9, page_label: '10', excerpt: 'Mảng: ***SORRY, THIS MED' };
  const third = { ...citation, id: 'cite3', ordinal: 3, page_index: 19, page_label: '20' };
  setup({ ask: async () => response({ ...answer, answer: 'Phần tử m[1][3] là con trỏ [2]. Mảng [3][2].', citations: [second, third] }) });
  await ready(); type(); submit();
  const chips = await screen.findAllByRole('button', { name: /^Nguồn \d, trang/ });
  expect(chips.slice(0, 3).map(chip => chip.textContent)).toEqual(['1 · tr.10Nguồn 1, trang 10', '2 · tr.20Nguồn 2, trang 20', '1 · tr.10Nguồn 1, trang 10']);
  expect(screen.getByRole('list', { name: 'Nguồn trích dẫn' })).toHaveTextContent('Mảng: [hình minh họa]');
});

it('UX4: nút hỏi nhanh gửi câu mẫu theo trang đang đọc, rồi hiện thanh thao tác', async () => {
  const { fetchMock } = setup(); await ready();
  fireEvent.click(screen.getByRole('button', { name: 'Tóm tắt ý chính' }));
  await screen.findByText('Trợ giảng đã trả lời.');
  const ask = fetchMock.mock.calls.find(([path]) => path === '/api/tutor/ask');
  expect(JSON.parse(String(ask?.[1]?.body))).toMatchObject({ question: 'Trang 3 nói về những ý chính nào?', page_index: 2, mode: 'answer', material_id: 'm1' });
  expect(screen.getByRole('group', { name: 'Thao tác với câu trả lời' })).toBeInTheDocument();
  // The quick questions stay within reach for the whole conversation.
  expect(within(screen.getByRole('group', { name: 'Hỏi nhanh về trang đang đọc' })).getAllByRole('button')).toHaveLength(3);
  expect(screen.getAllByRole('group', { name: 'Hỏi nhanh về trang đang đọc' })).toHaveLength(1);
});
