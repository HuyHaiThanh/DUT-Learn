import { useId, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/api/client';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { date } from './shared';

import type { FileInfo } from './shared';

export type { FileInfo };
export type Comment = { id: string; author_name: string; mine: boolean; body: string; created_at: string };

export const MAX_FILES = 5;
export const MAX_FILE_BYTES = 10 * 1024 * 1024;
export const FILE_EXTENSIONS = 'c h cpp cc hpp java py js ts cs sql go kt php ipynb txt md pdf zip'.split(' ');
export const ACCEPT = FILE_EXTENSIONS.map(ext => `.${ext}`).join(',');

export function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB`;
}

/** The same rules the server applies; shown per file before sending. */
export function fileProblem(file: Pick<File, 'name' | 'size'>): string | null {
  const ext = file.name.includes('.') ? file.name.split('.').pop()!.toLowerCase() : '';
  if (!FILE_EXTENSIONS.includes(ext)) return 'Không nhận loại tệp này.';
  if (file.size > MAX_FILE_BYTES) return 'Lớn hơn 10 MB.';
  return null;
}

/** Download links: always attachments (the server never renders a file inline). */
export function FileLinks({ files, base, label = 'Tệp đính kèm' }: { files: FileInfo[] | undefined; base: 'assignment-files' | 'submission-files'; label?: string }) {
  if (!files?.length) return null;
  return <ul className="file-links" aria-label={label}>{files.map(f => <li key={f.id}><a href={`/api/${base}/${f.id}`} download={f.filename}><Icon name="download" />{f.filename}</a> <span className="metadata">{formatSize(f.size_bytes)}</span></li>)}</ul>;
}

export function FilePicker({ files, onChange, disabled, limit = MAX_FILES }: { files: File[]; onChange: (files: File[]) => void; disabled?: boolean; limit?: number }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const id = useId();
  const add = (list: FileList | null) => { if (list?.length) onChange([...files, ...Array.from(list)]); };
  return <div className="file-picker">
    <div className={`file-drop${over ? ' is-over' : ''}`} onDragOver={e => { e.preventDefault(); if (!disabled) setOver(true); }} onDragLeave={() => setOver(false)} onDrop={e => { e.preventDefault(); setOver(false); if (!disabled) add(e.dataTransfer.files); }}>
      <Icon name="upload" /><span>Kéo thả tệp vào đây hoặc</span>
      <Button type="button" variant="outline" disabled={disabled} onClick={() => input.current?.click()}>Chọn tệp</Button>
      <input ref={input} id={id} type="file" multiple accept={ACCEPT} hidden onChange={e => { add(e.target.files); e.target.value = ''; }} />
    </div>
    <p className="metadata">Tối đa {limit} tệp, mỗi tệp ≤ 10 MB: mã nguồn, notebook, PDF, txt, md hoặc zip.</p>
    {files.length > 0 && <ul className="file-pending" aria-label="Tệp sẽ gửi">{files.map((f, index) => {
      const problem = fileProblem(f) ?? (index >= limit ? `Vượt quá ${limit} tệp.` : null);
      return <li key={`${f.name}-${index}`} className={problem ? 'has-problem' : undefined}>
        <span className="file-name">{f.name}</span> <span className="metadata">{formatSize(f.size)}</span>
        {problem && <span className="form-error" role="alert">{problem}</span>}
        <button type="button" className="link-button" disabled={disabled} onClick={() => onChange(files.filter((_, i) => i !== index))} aria-label={`Bỏ ${f.name}`}>Bỏ</button>
      </li>;
    })}</ul>}
  </div>;
}

export const filesOk = (files: File[], limit = MAX_FILES) => files.length <= limit && files.every(f => !fileProblem(f));

/** Comments between the student and the lecturers on one submission. */
export function Comments({ versionId }: { versionId: string }) {
  const client = useQueryClient();
  const key = ['submission-comments', versionId];
  const query = useQuery({ queryKey: key, queryFn: async () => { const data = await apiFetch<Comment[]>(`/submission-versions/${versionId}/comments`); return Array.isArray(data) ? data : []; }, retry: false });
  const [body, setBody] = useState('');
  const id = useId();
  const send = useMutation({ mutationFn: (text: string) => apiFetch<Comment>(`/submission-versions/${versionId}/comments`, { method: 'POST', body: JSON.stringify({ body: text }) }), onSuccess: () => { setBody(''); void client.invalidateQueries({ queryKey: key }); } });
  return <section className="submission-comments" aria-label="Bình luận">
    <h4 className="row-title">Bình luận</h4>
    {query.isError ? <p role="alert" className="form-error">Không tải được bình luận.</p> : (query.data ?? []).length === 0 ? <p className="metadata">Chưa có bình luận.</p>
      : <ol className="comment-list">{query.data!.map(c => <li key={c.id} className={c.mine ? 'mine' : undefined}><p className="metadata"><strong>{c.author_name}</strong> · {date(c.created_at)}</p><p className="assignment-content">{c.body}</p></li>)}</ol>}
    <form className="comment-form" onSubmit={e => { e.preventDefault(); if (body.trim() && !send.isPending) send.mutate(body.trim()); }}>
      <Label htmlFor={id} className="sr-only">Viết bình luận</Label>
      <textarea id={id} value={body} maxLength={2000} rows={2} placeholder="Viết bình luận…" onChange={e => setBody(e.target.value)} />
      <Button type="submit" variant="outline" disabled={send.isPending || !body.trim()}>{send.isPending ? 'Đang gửi…' : 'Gửi'}</Button>
    </form>
    {send.isError && <p role="alert" className="form-error">{send.error instanceof ApiError ? send.error.message : 'Không gửi được bình luận.'}</p>}
  </section>;
}

/** Lecturer: add or remove the assignment's own files. */
export function AssignmentFilesEditor({ assignmentId, files, closed }: { assignmentId: string; files: FileInfo[]; closed: boolean }) {
  const client = useQueryClient();
  const [picked, setPicked] = useState<File[]>([]);
  const room = MAX_FILES - files.length;
  const done = () => client.invalidateQueries({ queryKey: ['assignments'] });
  const upload = useMutation({ mutationFn: (list: File[]) => { const form = new FormData(); list.forEach(f => form.append('files', f)); return apiFetch<FileInfo[]>(`/assignments/${assignmentId}/files`, { method: 'POST', body: form }); }, onSuccess: () => { setPicked([]); void done(); } });
  const remove = useMutation({ mutationFn: (id: string) => apiFetch<void>(`/assignment-files/${id}`, { method: 'DELETE' }), onSuccess: () => void done() });
  const failed = upload.error ?? remove.error;
  return <section className="assignment-files-editor" aria-label="Tệp đề">
    <h3 className="section-title">Tệp đề</h3>
    {files.length === 0 ? <p className="metadata">Chưa có tệp đề.</p> : <ul className="file-links">{files.map(f => <li key={f.id}><a href={`/api/assignment-files/${f.id}`} download={f.filename}><Icon name="download" />{f.filename}</a> <span className="metadata">{formatSize(f.size_bytes)}</span>{!closed && <button type="button" className="link-button" disabled={remove.isPending} onClick={() => { if (window.confirm(`Xóa tệp “${f.filename}”?`)) remove.mutate(f.id); }}>Xóa</button>}</li>)}</ul>}
    {!closed && room > 0 && <><FilePicker files={picked} onChange={setPicked} disabled={upload.isPending} limit={room} />
      {picked.length > 0 && <Button type="button" disabled={upload.isPending || !filesOk(picked, room)} onClick={() => upload.mutate(picked)}>{upload.isPending ? 'Đang tải lên…' : `Tải lên ${picked.length} tệp`}</Button>}</>}
    {failed && <p role="alert" className="form-error">{failed instanceof ApiError ? failed.message : 'Không thực hiện được.'}</p>}
  </section>;
}
