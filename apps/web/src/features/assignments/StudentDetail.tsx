import { StatusPill } from '@/components/StatusPill';
import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useOutletContext, useParams } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import { sendEvent } from '@/features/events';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { date, ErrorMessage, request, useRefresh, type Assignment, type Version } from './shared';
import { SubmissionContent } from './SubmissionContent';
import { Comments, FileLinks, FilePicker, filesOk } from './files';
import { formatScore } from '@/lib/score';

function readDraft(storageKey: string | null): { content: string; key: string } | null {
  const raw = storageKey ? localStorage.getItem(storageKey) : null;
  if (!raw) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (value && typeof value === 'object' && 'content' in value && 'key' in value && typeof value.content === 'string' && typeof value.key === 'string' && value.content) return { content: value.content, key: value.key };
  } catch { /* not a stored draft */ }
  return null;
}

export function StudentDetail({ item }: { item: Assignment }) {
  const { me } = useOutletContext<{ me: { id: string } }>();
  const userId = me.id;
  const storageKey = userId ? `dutlearn:draft:${userId}:${item.id}` : null;
  // Content and idempotency key are stored together: resubmitting a restored draft after a
  // lost response must reuse the key, not create another version.
  const [restored] = useState(() => readDraft(storageKey));
  const [draft, setDraft] = useState(() => restored ?? { content: '', key: crypto.randomUUID() });
  // Files stay in memory only (a browser cannot store them); the text is kept in localStorage.
  const [files, setFiles] = useState<File[]>([]);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  // Other files make another request: a new key, stored with the text so a restored draft reuses it.
  const changeFiles = (next: File[]) => {
    setFiles(next);
    const fresh = { ...draft, key: crypto.randomUUID() };
    if (storageKey && fresh.content) localStorage.setItem(storageKey, JSON.stringify(fresh));
    setDraft(fresh);
    mutation.reset();
  };
  useEffect(() => {
    if (!draft.content && !files.length) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [draft.content, files.length]);
  const refresh = useRefresh();
  const query = useQuery({ queryKey: ['assignments', item.id, 'me'], queryFn: () => apiFetch<Version[]>(`/assignments/${item.id}/submissions/me`), retry: false });
  useRefusalWatch();
  const blocked = errorBlocks(query);
  const mutation = useMutation({ mutationFn: (sent: { content: string; key: string; files: File[] }) => {
      if (!sent.files.length) return request(`/assignments/${item.id}/submissions`, { content: sent.content, idempotency_key: sent.key });
      const form = new FormData();
      form.append('content', sent.content); form.append('idempotency_key', sent.key);
      sent.files.forEach(file => form.append('files', file));
      return apiFetch(`/assignments/${item.id}/submissions`, { method: 'POST', body: form });
    },
    // A slow success may land after the student left and started a new text: clear only what was sent.
    onSuccess: async (_, sent) => {
      if (storageKey && readDraft(storageKey)?.key === sent.key) localStorage.removeItem(storageKey);
      setDraft(current => { if (current.key !== sent.key) return current; setFiles([]); setSavedAt(null); return { content: '', key: crypto.randomUUID() }; });
      await refresh();
    },
    // Closed meanwhile: reload the assignment so the page stops offering submission; the draft stays stored.
    onError: error => { if (error instanceof ApiError && error.code === 'assignment_closed') void refresh(); } });
  const { classId = '' } = useParams();
  const feedback = query.data?.flatMap(v => v.grade ? [v.grade.revision_id] : []).join(',') ?? '';
  // The server dedupes repeats, so re-sending after a refetch is harmless.
  useEffect(() => { if (classId) for (const id of feedback.split(',').filter(Boolean)) void sendEvent(classId, 'feedback_viewed', id); }, [classId, feedback]);
  return <div className="assignment-blocks">{restored && <p role="status">Đã khôi phục bài đang soạn.</p>}
    {query.isPending && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải…</p>}<ErrorMessage error={query.error} retry={() => void query.refetch()} />
    {item.status === 'closed' ? <p className="state-panel">Bài tập đã đóng nộp.</p> : query.isSuccess && <section className="student-submission"><form className="admin-form" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate({ ...draft, files }); }}>
      {/* The label doubles as the section heading so the page does not say "Bài làm" twice. */}
      <Label htmlFor="submission-content" className="section-title">Bài làm</Label><textarea id="submission-content" value={draft.content} maxLength={20000} required={!files.length} disabled={mutation.isPending} onChange={e => { const next = { content: e.target.value, key: crypto.randomUUID() }; if (storageKey) { if (next.content) localStorage.setItem(storageKey, JSON.stringify(next)); else localStorage.removeItem(storageKey); } setDraft(next); setSavedAt(next.content ? new Date() : null); mutation.reset(); }} />
      <p className="metadata">{draft.content.length}/20.000{savedAt && ` · Đã lưu nháp lúc ${savedAt.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}`}</p>
      <FilePicker files={files} onChange={changeFiles} disabled={mutation.isPending} /><ErrorMessage error={mutation.error} />
      <div className="assignment-actions"><Button type="submit" disabled={mutation.isPending || (!draft.content.trim() && !files.length) || !filesOk(files)}>{mutation.isPending ? 'Đang gửi…' : query.data.length ? 'Nộp lại' : 'Nộp bài'}</Button>{mutation.isSuccess && <p role="status">Đã nộp bài.</p>}</div>
    </form></section>}
    <section><h3 className="section-title">Các lần nộp</h3><ul className="submission-list">{(blocked ? [] : query.data ?? []).map(v => <li className="submission-card" key={v.version_id}><h4 className="row-title">Lần {v.version_no} · <time dateTime={v.submitted_at}>{date(v.submitted_at)}</time>{v.is_late && <> · <StatusPill tone="warn" icon="clock">Nộp muộn</StatusPill></>}</h4><SubmissionContent content={v.content} /><FileLinks files={v.files} base="submission-files" label="Tệp đã nộp" />{v.grade && <section className="assignment-feedback">{v.grade.grade !== null && <h5 className="row-title">Điểm: {formatScore(v.grade.grade)}/10</h5>}<h5 className="row-title">Nhận xét</h5><p className="assignment-content">{v.grade.comment}</p></section>}</li>)}</ul></section>
    {!blocked && query.data?.length ? <Comments versionId={query.data.at(-1)!.version_id} /> : null}
  </div>;
}
