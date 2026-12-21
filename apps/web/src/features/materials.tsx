import { useEffect, useId, useState } from 'react';
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import type { ClassRole, Lesson } from '@/api/types';
import { isUnauthorized } from '@/features/auth';
import { LoginRedirect } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Icon, type IconName } from '@/components/icons';
import { ConfirmAction } from '@/features/crud';

export type VersionStatus = 'uploaded' | 'processing' | 'ready' | 'failed' | 'published' | 'superseded' | 'revoked';
export type Version = { id: string; version_no: number; status: VersionStatus; error: string | null };
export type Quality = { page_count: number; chunk_count: { text: number; code: number }; empty_pages: number; glued_tokens_before: number; glued_tokens_after: number };
export type Material = { id: string; title: string; lesson_id: string | null; kind: 'pdf' | 'text'; visibility?: 'students' | 'lecturers'; active_version_id: string | null; has_published_versions?: boolean; page_count?: number | null; versions?: Version[]; quality_report?: Quality | null; source_note?: string | null; license_note?: string | null; source_format?: SourceFormat | null; published_at?: string | null; opened?: boolean; last_page?: number | null };
export type SourceFormat = 'pdf' | 'slides' | 'document' | 'code' | 'notebook' | 'text' | 'markdown';

const FORMAT_LABEL: Record<SourceFormat, string> = { pdf: 'PDF', slides: 'Slide', document: 'Word', code: 'Mã nguồn', notebook: 'Notebook', text: 'Văn bản', markdown: 'Markdown' };

export function formatLabel(material: Pick<Material, 'kind' | 'source_format'>): string {
  if (material.source_format) return FORMAT_LABEL[material.source_format];
  return material.kind === 'pdf' ? 'PDF' : 'Văn bản';
}

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
// RV87: Office files become PDF pages on the server; code and notebooks are read as text.
export const PAGE_EXTENSIONS = ['.pdf', '.pptx', '.ppt', '.docx', '.doc', '.odp', '.odt'];
export const TEXT_EXTENSIONS = ['.txt', '.md', '.ipynb', '.c', '.h', '.cpp', '.cc', '.cxx', '.hpp', '.java', '.py', '.js', '.ts', '.cs', '.sql', '.go', '.kt', '.php'];
const FORMAT_HINT = 'PDF, PowerPoint, Word, TXT/MD, notebook hoặc tệp mã nguồn (UTF-8), tối đa 50 MB mỗi tệp.';

export function titleFromFile(name: string) {
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.')).toLowerCase() : '';
  // Source files keep their name: Stack.cpp and Stack.h are different materials.
  if (TEXT_EXTENSIONS.includes(ext) && !['.txt', '.md', '.ipynb'].includes(ext)) return name.slice(0, 200);
  const stem = name.includes('.') ? name.slice(0, name.lastIndexOf('.')) : name;
  return stem.replace(/[_]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 200) || name.slice(0, 200);
}

export function uploadFileError(file: File | null, allowed: string[]) {
  if (!file || !file.name) return 'Chọn tệp học liệu.';
  const ext = file.name.includes('.') ? file.name.slice(file.name.lastIndexOf('.')).toLowerCase() : '';
  if (!allowed.includes(ext)) return `${file.name}: chỉ nhận ${allowed.length > 8 ? FORMAT_HINT.replace(/, tối đa.*$/, '') : allowed.map(e => e.slice(1).toUpperCase()).join(', ')}.`;
  if (file.size > MAX_UPLOAD_BYTES) return `${file.name}: tệp vượt quá 50 MB.`;
  return null;
}

const statusLabels: Record<VersionStatus, string> = { uploaded: 'Đã tải lên', processing: 'Đang xử lý', ready: 'Sẵn sàng', failed: 'Xử lý lỗi', published: 'Đã công bố', superseded: 'Đã thay thế', revoked: 'Đã thu hồi' };

export function reconcileMaterialRole(client: QueryClient, classId: string, role: ClassRole) {
  client.removeQueries({ queryKey: ['materials', classId], predicate: query => query.queryKey[2] !== role });
}

export function useMaterials(classId: string, role: ClassRole) {
  const client = useQueryClient();
  useEffect(() => { reconcileMaterialRole(client, classId, role); }, [client, classId, role]);
  return useQuery({ queryKey: ['materials', classId, role], queryFn: () => apiFetch<Material[]>(`/classes/${classId}/materials`), retry: false,
    refetchInterval: query => query.state.data?.some(m => m.versions?.some(v => v.status === 'uploaded' || v.status === 'processing')) ? 3000 : false });
}

export function MaterialError({ error }: { error: Error | null }) {
  if (!error) return null;
  if (isUnauthorized(error)) return <LoginRedirect />;
  return <p role="alert" className="form-error">{error instanceof ApiError ? error.message : 'Không thể kết nối máy chủ. Vui lòng thử lại.'}</p>;
}

const FORMAT_ICON: Record<SourceFormat, IconName> = { pdf: 'file', slides: 'slides', document: 'file', code: 'code', notebook: 'code', text: 'note', markdown: 'note' };
const NEW_DAYS = 7;

/** Rough reading time: a slide page takes about a minute, a document page about two. */
export function readMinutes(material: Pick<Material, 'kind' | 'source_format' | 'page_count'>): number | null {
  const pages = material.page_count;
  if (!pages) return null;
  if (material.source_format === 'slides') return pages;
  if (material.source_format === 'code' || material.source_format === 'notebook') return Math.max(1, Math.ceil(pages * 1.5));
  return pages * 2;
}

export function durationLabel(minutes: number): string {
  if (minutes < 60) return `khoảng ${minutes} phút`;
  const hours = Math.floor(minutes / 60), rest = minutes % 60;
  return `khoảng ${hours} giờ${rest ? ` ${rest} phút` : ''}`;
}

/** Published in the last week and not opened yet by this student. */
export function isNewMaterial(material: Pick<Material, 'published_at' | 'opened'>, now = Date.now()): boolean {
  if (!material.published_at || material.opened !== false) return false;
  return now - new Date(material.published_at).getTime() <= NEW_DAYS * 86_400_000;
}

export function MaterialLinks({ materials }: { materials: Material[] }) {
  if (!materials.length) return <p className="metadata">Chưa có học liệu</p>;
  return <ul className="material-links">{materials.map(material => {
    const minutes = readMinutes(material);
    const resume = material.last_page != null && material.last_page > 0;
    const page = resume ? material.last_page! + 1 : 1;
    const fresh = isNewMaterial(material);
    return <li key={material.id}>{material.active_version_id && <Link to={`/doc/${material.active_version_id}?page=${page}`}>
      <span className="feature-icon icon-sky"><Icon name={material.source_format ? FORMAT_ICON[material.source_format] : material.kind === 'pdf' ? 'file' : 'note'} /></span>
      <span className="material-link-copy"><span className="material-title-line">{material.title}{fresh && <span className="new-dot">Mới</span>}</span><span className="metadata">{formatLabel(material)}{material.page_count != null ? ` · ${material.page_count} trang` : ''}{minutes ? ` · ${durationLabel(minutes)}` : ''}</span>
        {material.opened && <span className="material-state">{resume ? `Đọc tiếp trang ${page}` : <><Icon name="check" />Đã mở</>}</span>}</span>
      <span className="material-read">{resume ? 'Đọc tiếp' : 'Đọc'}</span>
    </Link>}</li>;
  })}</ul>;
}

function MaterialEditor({ classId, lessons, material, replace = false }: { classId: string; lessons: Lesson[]; material?: Material; replace?: boolean }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [lesson, setLesson] = useState('');
  const [visibility, setVisibility] = useState('students');
  const [fileError, setFileError] = useState<string | null>(null);
  const [fileCount, setFileCount] = useState(0);
  const [progress, setProgress] = useState<string | null>(null);
  const [failures, setFailures] = useState<string[]>([]);
  const id = useId();
  const client = useQueryClient();
  const edit = !!material && !replace;
  const label = replace ? 'Tải phiên bản mới' : edit ? 'Sửa học liệu' : 'Tải học liệu';
  const allowed = replace ? material?.kind === 'pdf' ? PAGE_EXTENSIONS : TEXT_EXTENSIONS : [...PAGE_EXTENSIONS, ...TEXT_EXTENSIONS];
  const batch = !edit && !replace && fileCount > 1;
  const mutation = useMutation({
    mutationFn: async (form: FormData) => {
      if (edit) return apiFetch(`/materials/${material.id}`, { method: 'PATCH', body: JSON.stringify({ title: title.trim(), lesson_id: lesson || null, visibility }) });
      if (replace) return apiFetch(`/materials/${material!.id}/versions`, { method: 'POST', body: form });
      const files = form.getAll('file').filter((f): f is File => f instanceof File);
      if (files.length <= 1) return apiFetch(`/classes/${classId}/materials`, { method: 'POST', body: form });
      // One material per file, sent one at a time so the server's ingest queue stays ordered.
      const failed: string[] = [];
      for (const [index, file] of files.entries()) {
        setProgress(`Đang tải ${index + 1}/${files.length}: ${file.name}`);
        const one = new FormData();
        for (const [key, value] of form.entries()) if (key !== 'file' && key !== 'title') one.append(key, value);
        one.append('file', file);
        one.append('title', titleFromFile(file.name));
        try { await apiFetch(`/classes/${classId}/materials`, { method: 'POST', body: one }); }
        catch (error) { if (isUnauthorized(error)) throw error; failed.push(`${file.name}: ${error instanceof ApiError ? error.message : 'không kết nối được máy chủ.'}`); }
      }
      setProgress(null);
      if (failed.length === files.length) { setFailures(failed); throw new Error(`Không tải được tệp nào trong ${files.length} tệp.`); }
      return { failed };
    },
    onSuccess: async result => {
      await client.invalidateQueries({ queryKey: ['materials', classId] });
      const failed = result && typeof result === 'object' && 'failed' in result ? (result as { failed: string[] }).failed : [];
      setFailures(failed);
      if (!failed.length) setOpen(false);
    },
    onError: () => { setProgress(null); void client.invalidateQueries({ queryKey: ['materials', classId] }); },
  });
  return <Dialog title={label} description={material ? material.title : `${FORMAT_HINT} Chọn nhiều tệp để tải cả thư mục bài giảng: mỗi tệp thành một học liệu.`} open={open} pending={mutation.isPending}
    onOpenChange={next => { setOpen(next); if (next) { mutation.reset(); setFileError(null); setFileCount(0); setProgress(null); setFailures([]); setTitle(material?.title ?? ''); setLesson(material?.lesson_id ?? ''); setVisibility(material?.visibility ?? 'students'); } }}
    trigger={<Button variant={material ? 'outline' : 'default'} aria-label={material ? `${label}: ${material.title}` : undefined}>{label}</Button>}>
    <form className="admin-form" aria-label={label} onSubmit={e => {
      e.preventDefault();
      if (mutation.isPending) return;
      const form = new FormData(e.currentTarget);
      if (!edit) {
        const input = e.currentTarget.elements.namedItem('file');
        const files = input instanceof HTMLInputElement && input.files ? [...input.files] : [];
        const problem = files.length ? files.map(file => uploadFileError(file, allowed)).find(Boolean) ?? null : uploadFileError(null, allowed);
        setFileError(problem);
        if (problem) return;
        form.delete('file');
        for (const file of files) form.append('file', file);
      }
      mutation.mutate(form);
    }}>
      <fieldset disabled={mutation.isPending} className="material-fields">
        {!edit && <div className="form-field"><Label htmlFor={`${id}-file`}>Tệp học liệu</Label><Input id={`${id}-file`} name="file" type="file" accept={allowed.join(',')} multiple={!replace} required aria-invalid={fileError ? true : undefined} aria-describedby={fileError ? `${id}-file-error` : undefined} onChange={e => {
          setFileError(null); setFailures([]);
          const files = e.currentTarget.files ? [...e.currentTarget.files] : [];
          setFileCount(files.length);
          if (files.length === 1 && !title.trim()) setTitle(titleFromFile(files[0].name));
        }} />{fileError && <p id={`${id}-file-error`} role="alert" className="form-error">{fileError}</p>}</div>}
        {!replace && <>
          {batch ? <p className="metadata">{fileCount} tệp: tiêu đề lấy theo tên tệp, có thể sửa sau. Bài học, phạm vi hiển thị, nguồn và giấy phép dưới đây áp dụng cho cả {fileCount} tệp.</p>
            : <div className="form-field"><Label htmlFor={`${id}-title`}>Tiêu đề</Label><Input id={`${id}-title`} name="title" value={title} onChange={e => setTitle(e.target.value)} maxLength={200} required /></div>}
          <div className="form-field"><Label htmlFor={`${id}-lesson`}>Bài học</Label><select id={`${id}-lesson`} name="lesson_id" value={lesson} onChange={e => setLesson(e.target.value)}><option value="">Học liệu chung của lớp</option>{lessons.map(l => <option key={l.id} value={l.id}>{l.title}</option>)}</select></div>
          <div className="form-field"><Label htmlFor={`${id}-visibility`}>Hiển thị cho</Label><select id={`${id}-visibility`} name="visibility" value={visibility} onChange={e => setVisibility(e.target.value)}><option value="students">Sinh viên</option><option value="lecturers">Chỉ giảng viên</option></select></div>
          {!edit && <><div className="form-field"><Label htmlFor={`${id}-source`}>Ghi nguồn</Label><Input id={`${id}-source`} name="source_note" /></div><div className="form-field"><Label htmlFor={`${id}-license`}>Giấy phép</Label><Input id={`${id}-license`} name="license_note" /></div></>}
        </>}
      </fieldset>
      {progress && <p role="status" className="metadata">{progress}</p>}
      {failures.length > 0 && <div role="alert" className="form-error"><p>Không tải được {failures.length} tệp; các tệp khác đã tải lên:</p><ul>{failures.map(f => <li key={f}>{f}</li>)}</ul></div>}
      <MaterialError error={mutation.error} />
      <Button type="submit" disabled={mutation.isPending || (!replace && !batch && !title.trim())}>{mutation.isPending ? 'Đang lưu…' : edit ? 'Lưu thay đổi' : batch ? `Tải lên ${fileCount} tệp` : 'Tải lên'}</Button>
    </form>
  </Dialog>;
}

function QualityReport({ report }: { report: Quality | null | undefined }) {
  if (!report) return <p className="metadata">Chưa có báo cáo chất lượng.</p>;
  return <div className="quality-report"><h4>Báo cáo chất lượng</h4><dl>
    <dt>Số trang</dt><dd>{report.page_count}</dd><dt>Số đoạn</dt><dd>{report.chunk_count.text + report.chunk_count.code} (văn bản: {report.chunk_count.text}, mã: {report.chunk_count.code})</dd>
    <dt>Trang trống / ít chữ</dt><dd>{report.empty_pages}</dd><dt>Chữ dính trước / sau</dt><dd>{report.glued_tokens_before} / {report.glued_tokens_after}</dd>
  </dl><p className="metadata">Chữ dính là số token nghi ngờ do bộ trích xuất phát hiện.{report.glued_tokens_before > 0 && ` Sau xử lý còn ${Math.round(report.glued_tokens_after / report.glued_tokens_before * 100)}% so với trước.`}</p></div>;
}

function VersionAction({ classId, material, version, action }: { classId: string; material: Material; version: Version; action: 'publish' | 'revoke' | 'reprocess' }) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const label = action === 'publish' ? 'Công bố' : action === 'revoke' ? 'Thu hồi' : 'Xử lý lại';
  const detail = useQuery({ queryKey: ['material-version', version.id], queryFn: () => apiFetch<{ quality_report: Omit<Quality, 'empty_pages'> & { empty_pages: number[] } | null }>(`/material-versions/${version.id}`), enabled: open && action === 'publish', retry: false });
  useRefusalWatch();
  const mutation = useMutation({ mutationFn: () => apiFetch(`/material-versions/${version.id}/${action}`, { method: 'POST' }),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['materials', classId] }); setOpen(false); },
    onError: () => { void client.invalidateQueries({ queryKey: ['materials', classId] }); },
  });
  return <Dialog title={`${label} học liệu`} description={`${material.title} · phiên bản ${version.version_no}. ${action === 'revoke' ? 'Sau khi thu hồi, sinh viên sẽ không đọc/trích dẫn được nữa. Không hoàn tác được: muốn dùng lại phải tải lên phiên bản mới.' : action === 'publish' ? 'Sinh viên được cấp quyền sẽ đọc được phiên bản này; bản công bố cũ sẽ được thay thế.' : 'Thử xử lý lại tệp đã tải lên.'}`}
    open={open} pending={mutation.isPending} focusCancel onOpenChange={next => { setOpen(next); if (next) mutation.reset(); }}
    trigger={<Button variant="outline" aria-label={`${label}: ${material.title}, phiên bản ${version.version_no}`}>{label}</Button>}>
    {action === 'publish' && <>{detail.isFetching && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải báo cáo chất lượng…</p>}<MaterialError error={detail.error} /><QualityReport report={!errorBlocks(detail) && detail.data?.quality_report ? { ...detail.data.quality_report, empty_pages: detail.data.quality_report.empty_pages.length } : null} /></>}
    <div className="admin-form"><MaterialError error={mutation.error} /><Button disabled={mutation.isPending || (action === 'publish' && !detail.isSuccess)} onClick={() => { if (!mutation.isPending) mutation.mutate(); }}>{mutation.isPending ? 'Đang lưu…' : 'Xác nhận'}</Button></div>
  </Dialog>;
}

export function LecturerMaterials({ classId, lessons }: { classId: string; lessons: Lesson[] }) {
  const query = useMaterials(classId, 'lecturer');
  // A transient refetch error keeps the last list (and any open editor); losing access hides it,
  // also after switching tabs, until a later successful response.
  useRefusalWatch();
  const lostAccess = errorBlocks(query);
  return <section aria-labelledby="materials-heading" className="materials-section" aria-busy={query.isFetching}>
    <div className="admin-heading"><h2 id="materials-heading" className="section-title">Học liệu</h2><MaterialEditor classId={classId} lessons={lessons} /></div>
    {query.isPending && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải học liệu…</p>}
    <MaterialError error={query.error} />{query.isError && <Button variant="outline" onClick={() => void query.refetch()}>Thử tải lại học liệu</Button>}
    {!lostAccess && query.data && (query.data.length ? <ul className="list-panel material-list">{query.data.map(material => {
      const versions = material.versions ?? [];
      const latest = versions.reduce<Version | undefined>((current, v) => !current || v.version_no > current.version_no ? v : current, undefined);
      const active = versions.find(v => v.id === material.active_version_id);
      return <li key={material.id} className="material-row">
        <h3 className="row-title">{material.title}</h3><p className="metadata">{lessons.find(l => l.id === material.lesson_id)?.title ?? 'Học liệu chung của lớp'} · {material.visibility === 'students' ? 'Sinh viên' : 'Chỉ giảng viên'}</p>
        <p className="metadata">Đang công bố: {active ? `phiên bản ${active.version_no}` : 'Chưa có'}</p>
        {/* Access follows the material (I2); a draft lesson only hides it from students' lesson list. */}
        {active && material.visibility === 'students' && lessons.find(l => l.id === material.lesson_id)?.is_published === false && <p className="metadata draft-lesson-note"><Icon name="alert" />Bài học đang là nháp: sinh viên chưa thấy học liệu này trong danh sách bài học, nhưng trợ giảng vẫn dùng được nội dung. Công bố bài học để sinh viên mở được.</p>}
        {latest && <p>Bản mới nhất: {latest.version_no} · <span className={`material-status status-${latest.status}`}><Icon name={latest.status === 'revoked' ? 'lock' : latest.status === 'failed' ? 'alert' : ['ready', 'published'].includes(latest.status) ? 'check' : 'clock'} />{statusLabels[latest.status]}</span></p>}
        {latest?.status === 'ready' && <QualityReport report={material.quality_report} />}
        <div className="material-actions"><MaterialEditor classId={classId} lessons={lessons} material={material} /><MaterialEditor classId={classId} lessons={lessons} material={material} replace />
          {material.has_published_versions === false && <ConfirmAction label="Xóa học liệu" name={material.title} description={`Xóa vĩnh viễn “${material.title}”, mọi phiên bản, đoạn văn bản và vị trí đọc? Chỉ xóa được học liệu chưa từng công bố, không đang xử lý và chưa được tham chiếu.`} action={() => apiFetch(`/materials/${material.id}`, { method: 'DELETE' })} queryKeys={[[ 'materials', classId ]]} />}
        </div>
        <ul className="version-list">{versions.map(version => <li key={version.id}><span>Phiên bản {version.version_no} · <span className={`material-status status-${version.status}`}><Icon name={version.status === 'revoked' ? 'lock' : version.status === 'failed' ? 'alert' : ['ready', 'published'].includes(version.status) ? 'check' : 'clock'} />{statusLabels[version.status]}</span></span>
          <div className="material-actions"><Link to={`/doc/${version.id}?page=1`}>Đọc phiên bản {version.version_no}</Link>
            {version.status === 'ready' && <VersionAction classId={classId} material={material} version={version} action="publish" />}
            {version.status === 'failed' && <VersionAction classId={classId} material={material} version={version} action="reprocess" />}
            {['ready', 'published', 'superseded'].includes(version.status) && <VersionAction classId={classId} material={material} version={version} action="revoke" />}
          </div>{version.status === 'failed' && <p role="alert" className="form-error">{version.error ?? 'Không thể xử lý tệp.'}</p>}</li>)}</ul>
      </li>;
    })}</ul> : <p className="state-panel">Chưa có học liệu. Chọn “Tải học liệu” để bắt đầu.</p>)}
  </section>;
}
