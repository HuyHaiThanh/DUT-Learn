import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { LecturerMaterials, MaterialLinks, useMaterials, type Material, type VersionStatus } from './materials';

const report = { page_count: 2, chunk_count: { text: 3, code: 1 }, empty_pages: 0, glued_tokens_before: 4, glued_tokens_after: 1 };
const material = (status: VersionStatus, id: string = status): Material => ({ id, title: `Tài liệu ${id}`, lesson_id: null, kind: 'pdf', visibility: 'students', active_version_id: status === 'published' ? `v-${id}` : null, versions: [{ id: `v-${id}`, version_no: 1, status, error: status === 'failed' ? 'PDF không có văn bản' : null }], quality_report: report });
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

it.each([true, false])('nút xóa dùng lịch sử công bố từ DTO: %s', async published => {
  setup([{ ...material('revoked'), has_published_versions: published }]);
  await screen.findByRole('heading', { name: 'Tài liệu revoked' });
  const button = screen.queryByRole('button', { name: 'Xóa học liệu: Tài liệu revoked' });
  if (published) expect(button).not.toBeInTheDocument();
  else expect(button).toBeInTheDocument();
});

it.each([204, 409])('xóa học liệu qua xác nhận, kết quả %s', async status => {
  const { mock } = setup([{ ...material('ready'), has_published_versions: false }], () => status === 204 ? new Response(null, { status }) : response({ error: { code: 'material_in_use', message: 'Học liệu đang được sử dụng. Hãy thu hồi.' } }, status));
  fireEvent.click(await screen.findByRole('button', { name: 'Xóa học liệu: Tài liệu ready' }));
  expect(mock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  if (status === 409) expect(await screen.findByRole('alert')).toHaveTextContent('Hãy thu hồi.');
  else await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(mock.mock.calls.find(([, init]) => init?.method === 'DELETE')?.[0]).toBe('/api/materials/ready');
});
function setup(items: Material[], write?: (path: string, init: RequestInit) => Response | Promise<Response>) {
  const mock = vi.fn(async (path: string, init: RequestInit = {}) => {
    if (init.method) return write?.(path, init) ?? response({});
    if (path === '/api/classes/c1/materials') return response(items);
    if (path.startsWith('/api/material-versions/')) return response({ quality_report: { ...report, empty_pages: [] } });
    throw new Error(`Unexpected ${path}`);
  });
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><LecturerMaterials classId="c1" lessons={[{ id: 'l1', title: 'Con trỏ', position: 0, is_published: true }]} /></MemoryRouter></QueryClientProvider>);
  return { mock, client };
}
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it('GV thấy đủ trạng thái, báo cáo và lỗi theo từng phiên bản', async () => {
  setup((['uploaded', 'processing', 'ready', 'failed', 'published', 'superseded', 'revoked'] as const).map(s => material(s)));
  expect(await screen.findByRole('heading', { name: 'Tài liệu ready' })).toBeInTheDocument();
  for (const label of ['Đã tải lên', 'Đang xử lý', 'Sẵn sàng', 'Xử lý lỗi', 'Đã công bố', 'Đã thay thế', 'Đã thu hồi']) expect(screen.getAllByText(label).length).toBeGreaterThan(0);
  expect(screen.getByRole('alert')).toHaveTextContent('PDF không có văn bản');
  expect(screen.getByText('4 (văn bản: 3, mã: 1)')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Xử lý lại: Tài liệu failed, phiên bản 1' })).toBeInTheDocument();
  expect(screen.getAllByText('Đang công bố: phiên bản 1')).toHaveLength(1);
});

it('thu hồi chỉ gửi sau xác nhận, thông báo hậu quả và focus Hủy', async () => {
  const { mock } = setup([material('published')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Thu hồi: Tài liệu published, phiên bản 1' }));
  expect(screen.getByRole('dialog')).toHaveTextContent('sinh viên sẽ không đọc/trích dẫn được nữa');
  expect(screen.getByRole('dialog')).toHaveTextContent('Không hoàn tác được: muốn dùng lại phải tải lên phiên bản mới.');
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Hủy' })).toHaveFocus());
  fireEvent.click(screen.getByRole('button', { name: 'Hủy' }));
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  fireEvent.click(screen.getByRole('button', { name: 'Thu hồi: Tài liệu published, phiên bản 1' }));
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method)!;
  expect(path).toBe('/api/material-versions/v-published/revoke');
  expect(new Headers(init?.headers).get('X-DUT-CSRF')).toBe('1');
});

it('công bố tải báo cáo đúng phiên bản và chờ xác nhận', async () => {
  const { mock } = setup([material('ready')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Công bố: Tài liệu ready, phiên bản 1' }));
  const dialog = screen.getByRole('dialog');
  expect(await within(dialog).findByText('4 (văn bản: 3, mã: 1)')).toBeInTheDocument();
  expect(mock.mock.calls.some(([, init]) => init?.method)).toBe(false);
  fireEvent.click(within(dialog).getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/material-versions/v-ready/publish', expect.objectContaining({ method: 'POST' })));
});

it('tải học liệu gửi multipart đầy đủ, không tự đặt Content-Type', async () => {
  const { mock } = setup([]);
  fireEvent.click(screen.getByRole('button', { name: 'Tải học liệu' }));
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: 'Con trỏ' } });
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [new File(['PDF'], 'lesson.pdf', { type: 'application/pdf' })] } });
  fireEvent.change(screen.getByLabelText('Bài học'), { target: { value: 'l1' } });
  fireEvent.change(screen.getByLabelText('Hiển thị cho'), { target: { value: 'lecturers' } });
  fireEvent.change(screen.getByLabelText('Ghi nguồn'), { target: { value: 'VOER' } });
  fireEvent.change(screen.getByLabelText('Giấy phép'), { target: { value: 'CC BY' } });
  fireEvent.submit(screen.getByRole('form', { name: 'Tải học liệu' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = mock.mock.calls.find(([, init]) => init?.method === 'POST')!;
  expect(path).toBe('/api/classes/c1/materials');
  const form = init?.body as FormData;
  expect(['title', 'lesson_id', 'visibility', 'source_note', 'license_note'].map(k => form.get(k))).toEqual(['Con trỏ', 'l1', 'lecturers', 'VOER', 'CC BY']);
  expect(form.get('file')).toBeInstanceOf(File);
  expect(new Headers(init?.headers).has('Content-Type')).toBe(false);
});

it('sửa hiển thị/bài học và xử lý lỗi API giữ hộp thoại', async () => {
  const { mock } = setup([material('ready')], () => response({ error: { message: 'Không thể lưu' } }, 409));
  fireEvent.click(await screen.findByRole('button', { name: 'Sửa học liệu: Tài liệu ready' }));
  fireEvent.change(screen.getByLabelText('Hiển thị cho'), { target: { value: 'lecturers' } });
  fireEvent.change(screen.getByLabelText('Bài học'), { target: { value: 'l1' } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu thay đổi' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Không thể lưu');
  const [, init] = mock.mock.calls.find(([, init]) => init?.method === 'PATCH')!;
  expect(JSON.parse(String(init?.body))).toEqual({ title: 'Tài liệu ready', visibility: 'lecturers', lesson_id: 'l1' });
  expect(screen.getByLabelText('Bài học')).toHaveValue('l1');
});

it('SV mở đúng bản active từ học liệu của bài học', () => {
  render(<MemoryRouter><MaterialLinks materials={[material('published')]} /></MemoryRouter>);
  expect(screen.getByRole('link', { name: /Tài liệu published/ })).toHaveAttribute('href', '/doc/v-published?page=1');
});

it.each(['ready', 'failed'] as const)('poll mỗi 3 giây khi đang xử lý, dừng khi %s', async finalStatus => {
  vi.useFakeTimers();
  let status: VersionStatus = 'processing';
  const mock = vi.fn(async () => response([material(status)]));
  vi.stubGlobal('fetch', mock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { unmount } = renderHook(() => useMaterials('c1', 'lecturer'), { wrapper });
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(mock).toHaveBeenCalledTimes(1);
  status = finalStatus;
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(mock).toHaveBeenCalledTimes(2);
  await act(async () => { await vi.advanceTimersByTimeAsync(9000); });
  expect(mock).toHaveBeenCalledTimes(2);
  unmount(); client.clear();
});

it('tải phiên bản mới chỉ gửi tệp tới học liệu tương ứng', async () => {
  const { mock } = setup([material('published')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Tải phiên bản mới: Tài liệu published' }));
  expect(screen.queryByLabelText('Tiêu đề')).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [new File(['PDF'], 'new.pdf')] } });
  fireEvent.submit(screen.getByRole('form', { name: 'Tải phiên bản mới' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/materials/published/versions', expect.objectContaining({ method: 'POST' })));
});

it('xử lý lại phiên bản failed gọi API sau xác nhận', async () => {
  const { mock } = setup([material('failed')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Xử lý lại: Tài liệu failed, phiên bản 1' }));
  fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
  await waitFor(() => expect(mock).toHaveBeenCalledWith('/api/material-versions/v-failed/reprocess', expect.objectContaining({ method: 'POST' })));
});

it('lỗi tải lại tạm thời giữ danh sách và hộp thoại sửa đang soạn', async () => {
  let fail = false;
  const { mock, client } = setup([material('processing')]);
  mock.mockImplementation(async (path: string, init: RequestInit = {}) => {
    if (init.method) return response({});
    if (fail) return response({ error: { code: 'internal', message: 'Lỗi máy chủ' } }, 500);
    return response(path === '/api/classes/c1/materials' ? [material('processing')] : {});
  });
  fireEvent.click(await screen.findByRole('button', { name: 'Sửa học liệu: Tài liệu processing' }));
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: 'Tiêu đề chưa lưu' } });
  fail = true;
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  expect(await screen.findByText('Lỗi máy chủ')).toBeInTheDocument();
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(screen.getByLabelText('Tiêu đề')).toHaveValue('Tiêu đề chưa lưu');
  expect(screen.getByRole('button', { name: 'Thử tải lại học liệu', hidden: true })).toBeInTheDocument();
});

it.each([403, 404])('mất quyền (%s) khi tải lại thì ẩn danh sách', async status => {
  let fail = false;
  const { mock, client } = setup([material('ready')]);
  mock.mockImplementation(async (path: string, init: RequestInit = {}) => {
    if (init.method) return response({});
    if (fail) return response({ error: { code: 'forbidden', message: 'Bạn không có quyền.' } }, status);
    return response(path === '/api/classes/c1/materials' ? [material('ready')] : {});
  });
  await screen.findByRole('heading', { name: 'Tài liệu ready' });
  fail = true;
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  expect(await screen.findByText('Bạn không có quyền.')).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Tài liệu ready' })).not.toBeInTheDocument();
});

it.each([
  ['notes.xlsx', 10, 'notes.xlsx: chỉ nhận PDF, PowerPoint, Word, TXT/MD, notebook hoặc tệp mã nguồn (UTF-8).'],
  ['big.pdf', 50 * 1024 * 1024 + 1, 'big.pdf: tệp vượt quá 50 MB.'],
])('chặn tệp %s trước khi gửi', async (name, size, message) => {
  const { mock } = setup([]);
  fireEvent.click(screen.getByRole('button', { name: 'Tải học liệu' }));
  fireEvent.change(screen.getByLabelText('Tiêu đề'), { target: { value: 'Con trỏ' } });
  const file = new File(['x'], name);
  Object.defineProperty(file, 'size', { value: size });
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [file] } });
  fireEvent.submit(screen.getByRole('form', { name: 'Tải học liệu' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(message);
  expect(screen.getByLabelText('Tệp học liệu')).toHaveAttribute('aria-invalid', 'true');
  expect(mock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
});

it('tải phiên bản mới của PDF không nhận tệp văn bản', async () => {
  const { mock } = setup([material('published')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Tải phiên bản mới: Tài liệu published' }));
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [new File(['x'], 'a.TXT')] } });
  fireEvent.submit(screen.getByRole('form', { name: 'Tải phiên bản mới' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('a.TXT: chỉ nhận PDF, PPTX, PPT, DOCX, DOC, ODP, ODT.');
  expect(mock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
});

it('nhận PowerPoint/Word/mã nguồn/notebook và tự điền tiêu đề từ tên tệp', async () => {
  const { mock } = setup([]);
  fireEvent.click(screen.getByRole('button', { name: 'Tải học liệu' }));
  const input = screen.getByLabelText('Tệp học liệu');
  for (const ext of ['.pptx', '.docx', '.cpp', '.ipynb', '.pdf']) expect(input.getAttribute('accept')).toContain(ext);
  fireEvent.change(input, { target: { files: [new File(['PK'], 'OOP3_Ke_thua.pptx')] } });
  expect(screen.getByLabelText('Tiêu đề')).toHaveValue('OOP3 Ke thua');
  fireEvent.submit(screen.getByRole('form', { name: 'Tải học liệu' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const form = mock.mock.calls.find(([, init]) => init?.method === 'POST')![1]!.body as FormData;
  expect(form.get('title')).toBe('OOP3 Ke thua');
  expect((form.get('file') as File).name).toBe('OOP3_Ke_thua.pptx');
});

it('chọn nhiều tệp: mỗi tệp một học liệu, báo riêng tệp lỗi và giữ hộp thoại', async () => {
  const { mock } = setup([], (_path, init) => {
    const file = (init.body as FormData).get('file') as File;
    return file.name === 'b.docx' ? response({ error: { code: 'unsupported_file', message: 'Tệp không đúng định dạng Word.' } }, 415) : response({});
  });
  fireEvent.click(screen.getByRole('button', { name: 'Tải học liệu' }));
  fireEvent.change(screen.getByLabelText('Bài học'), { target: { value: 'l1' } });
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [new File(['%PDF'], 'a.pdf'), new File(['x'], 'b.docx'), new File(['int main(){}'], 'c_main.cpp')] } });
  expect(screen.queryByLabelText('Tiêu đề')).not.toBeInTheDocument();
  fireEvent.submit(screen.getByRole('form', { name: 'Tải học liệu' }));
  expect(await screen.findByText(/Không tải được 1 tệp/)).toBeInTheDocument();
  expect(screen.getByText('b.docx: Tệp không đúng định dạng Word.')).toBeInTheDocument();
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  const posts = mock.mock.calls.filter(([, init]) => init?.method === 'POST').map(([path, init]) => [path, (init!.body as FormData).get('title'), (init!.body as FormData).get('lesson_id'), (init!.body as FormData).getAll('file').length]);
  expect(posts).toEqual([['/api/classes/c1/materials', 'a', 'l1', 1], ['/api/classes/c1/materials', 'b', 'l1', 1], ['/api/classes/c1/materials', 'c_main.cpp', 'l1', 1]]);
});

it('chọn nhiều tệp đều thành công thì đóng hộp thoại; tải phiên bản mới chỉ nhận một tệp', async () => {
  const { mock } = setup([material('published')]);
  fireEvent.click(await screen.findByRole('button', { name: 'Tải học liệu' }));
  fireEvent.change(screen.getByLabelText('Tệp học liệu'), { target: { files: [new File(['%PDF'], 'a.pdf'), new File(['# x'], 'b.md')] } });
  expect(screen.getByRole('button', { name: 'Tải lên 2 tệp' })).toBeInTheDocument();
  fireEvent.submit(screen.getByRole('form', { name: 'Tải học liệu' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(mock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(2);
  fireEvent.click(screen.getByRole('button', { name: 'Tải phiên bản mới: Tài liệu published' }));
  expect(screen.getByLabelText('Tệp học liệu')).not.toHaveAttribute('multiple');
});

it.each([403, 404])('sau khi mất quyền (%s), lỗi 500 tiếp theo vẫn ẩn danh sách đến khi tải lại thành công', async status => {
  let next: 'ok' | 'denied' | 'error' = 'ok';
  const { mock, client } = setup([material('ready')]);
  mock.mockImplementation(async (path: string, init: RequestInit = {}) => {
    if (init.method) return response({});
    if (next === 'denied') return response({ error: { code: 'forbidden', message: 'Bạn không có quyền.' } }, status);
    if (next === 'error') return response({ error: { code: 'internal', message: 'Lỗi máy chủ' } }, 500);
    return response(path === '/api/classes/c1/materials' ? [material('ready')] : {});
  });
  await screen.findByRole('heading', { name: 'Tài liệu ready' });
  next = 'denied';
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  await screen.findByText('Bạn không có quyền.');
  next = 'error';
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  await screen.findByText('Lỗi máy chủ');
  expect(screen.queryByRole('heading', { name: 'Tài liệu ready' })).not.toBeInTheDocument();
  next = 'ok';
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  expect(await screen.findByRole('heading', { name: 'Tài liệu ready' })).toBeInTheDocument();
});

it('mất quyền rồi lỗi máy chủ, chuyển tab và quay lại vẫn ẩn danh sách', async () => {
  let next: 'ok' | 'denied' | 'error' = 'ok';
  const { mock, client } = setup([material('ready')]);
  mock.mockImplementation(async (path: string, init: RequestInit = {}) => {
    if (init.method) return response({});
    if (next === 'denied') return response({ error: { code: 'not_found', message: 'Không tìm thấy lớp.' } }, 404);
    if (next === 'error') return response({ error: { code: 'internal', message: 'Lỗi máy chủ' } }, 503);
    return response(path === '/api/classes/c1/materials' ? [material('ready')] : {});
  });
  await screen.findByRole('heading', { name: 'Tài liệu ready' });
  next = 'denied';
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  await screen.findByText('Không tìm thấy lớp.');
  next = 'error';
  await act(async () => { await client.refetchQueries({ queryKey: ['materials', 'c1'] }); });
  await screen.findByText('Lỗi máy chủ');
  cleanup(); // Another tab, then back: the component remounts on the same cache.
  render(<QueryClientProvider client={client}><MemoryRouter><LecturerMaterials classId="c1" lessons={[]} /></MemoryRouter></QueryClientProvider>);
  await screen.findByText('Lỗi máy chủ');
  expect(screen.queryByRole('heading', { name: 'Tài liệu ready' })).not.toBeInTheDocument();
});
