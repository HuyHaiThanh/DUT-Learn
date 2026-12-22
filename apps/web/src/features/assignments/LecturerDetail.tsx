import { useEffect, useId, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useOutletContext } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Confirm, date, ErrorMessage, request, useRefresh, type Assignment, type Grade, type Student, type Version } from './shared';
import { SubmissionContent } from './SubmissionContent';
import { Comments, FileLinks } from './files';
import { Icon } from '@/components/icons';
import { formatScore, parseScore } from '@/lib/score';
import { StatusPill } from '@/components/StatusPill';

// Unsaved grading survives in-app navigation (sessionStorage, cleared on logout via the
// shared `dutlearn:draft:` prefix). The stored signature is the revision the draft was
// based on, so a draft restored over a newer revision still shows the conflict warning.
type GradeDraft = { grade: string; comment: string; base: { signature: string; grade: string; comment: string } };
const draftKey = (userId: string, versionId: string) => `dutlearn:draft:${userId}:grade:${versionId}`;
const selectionKey = (userId: string, assignmentId: string) => `dutlearn:draft:${userId}:grading:${assignmentId}`;
function readJson<T>(key: string, valid: (value: unknown) => value is T): T | null {
  try { const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? 'null'); return valid(value) ? value : null; } catch { return null; }
}
const strings = (v: unknown, keys: string[]) => !!v && typeof v === 'object' && keys.every(k => typeof (v as Record<string, unknown>)[k] === 'string');
const isDraft = (v: unknown): v is GradeDraft => strings(v, ['grade', 'comment']) && strings((v as { base?: unknown }).base, ['signature', 'grade', 'comment']);
const isSelection = (v: unknown): v is { studentId: string; versionId: string } => strings(v, ['studentId', 'versionId']);
function useUserId() { return useOutletContext<{ me: { id: string } }>().me.id; }

function Grading({ item, versionId, onDirty }: { item: Assignment; versionId: string; onDirty: (dirty: boolean) => void }) {
  const refresh = useRefresh();
  const query = useQuery({ queryKey: ['assignments', item.id, 'version', versionId], queryFn: () => apiFetch<Version & { revisions: Grade[] }>(`/submission-versions/${versionId}`), retry: false });
  if (query.isPending) return <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải…</p>;
  if (query.isError) return <ErrorMessage error={query.error} retry={() => void query.refetch()} />;
  const version = query.data;
  return <GradeForm key={versionId} version={version} refresh={refresh} onDirty={onDirty} />;
}
function GradeForm({ version, refresh, onDirty }: { version: Version & { revisions: Grade[] }; refresh: () => Promise<unknown>; onDirty: (dirty: boolean) => void }) {
  const formId = useId();
  const userId = useUserId();
  const storageKey = draftKey(userId, version.id);
  const latest = version.revisions.at(-1);
  const savedGrade = latest?.grade == null ? '' : formatScore(latest.grade);
  const savedComment = latest?.comment ?? '';
  const incoming = JSON.stringify([latest?.revision_id, latest?.grade, latest?.comment]);
  const [restored] = useState(() => readJson(storageKey, isDraft));
  const [grade, setGrade] = useState(restored?.grade ?? savedGrade);
  const [comment, setComment] = useState(restored?.comment ?? savedComment);
  const [base, setBase] = useState(restored?.base ?? { signature: incoming, grade: savedGrade, comment: savedComment });
  const dirty = grade !== base.grade || comment !== base.comment;
  useEffect(() => {
    if (dirty) sessionStorage.setItem(storageKey, JSON.stringify({ grade, comment, base } satisfies GradeDraft));
    else sessionStorage.removeItem(storageKey);
  }, [dirty, grade, comment, base, storageKey]);
  const stale = dirty && base.signature !== incoming;
  const applyLatest = () => {
    const nextGrade = latest?.grade == null ? '' : formatScore(latest.grade);
    const nextComment = latest?.comment ?? '';
    setGrade(nextGrade); setComment(nextComment);
    setBase({ signature: incoming, grade: nextGrade, comment: nextComment });
  };
  useEffect(() => {
    if (!dirty && base.signature !== incoming) {
      const nextGrade = latest?.grade == null ? '' : formatScore(latest.grade);
      const nextComment = latest?.comment ?? '';
      setGrade(nextGrade); setComment(nextComment);
      setBase({ signature: incoming, grade: nextGrade, comment: nextComment });
    }
  }, [incoming, dirty, base.signature, latest]);
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const invalid = grade.trim() !== '' && parseScore(grade) === null;
  const changed = (grade.trim() === '' ? null : parseScore(grade)) !== (latest?.grade ?? null) || comment !== (latest?.comment ?? '');
  // The baseline comes from the saved revision, so a remote change that lands while the
  // save is in flight is still detected on the next refetch.
  const mutation = useMutation({
    mutationFn: (sent: { grade: string; comment: string; baseSignature: string }) => request<Grade>(`/submission-versions/${version.id}/grades`, { grade: sent.grade.trim() === '' ? null : parseScore(sent.grade), comment: sent.comment }),
    onSuccess: async (saved, sent) => {
      // This also runs after the form unmounted: a newer draft typed in a remounted form stays stored.
      const stored = readJson(storageKey, isDraft);
      if (!stored || (stored.grade === sent.grade && stored.comment === sent.comment && stored.base.signature === sent.baseSignature)) sessionStorage.removeItem(storageKey);
      setBase({ signature: JSON.stringify([saved.revision_id, saved.grade, saved.comment]), grade: sent.grade, comment: sent.comment });
      await refresh();
    },
  });
  return <section className="assignment-grading"><div className="info-card"><h3 className="section-title">Bài nộp</h3><SubmissionContent content={version.content} /><FileLinks files={version.files} base="submission-files" label="Tệp bài nộp" />{(version.files?.length ?? 0) > 0 && <a className="archive-link" href={`/api/submission-versions/${version.version_id ?? version.id}/archive`} download><Icon name="download" />Tải cả bài (.zip)</a>}<Comments versionId={version.version_id ?? version.id} /></div><div className="assignment-grading-details">
    <section><h3 className="section-title">Chấm bài</h3>
    <p className="metadata">Áp dụng tiêu chí ở phần trên.</p>
    <form id={formId} className="admin-form" onSubmit={e => { e.preventDefault(); if (!mutation.isPending && !invalid) mutation.mutate({ grade, comment, baseSignature: base.signature }); }}>
      <Label htmlFor="grade-value">Điểm</Label><Input id="grade-value" type="text" inputMode="decimal" value={grade} aria-invalid={invalid} aria-describedby={invalid ? 'grade-error' : undefined} disabled={mutation.isPending} onChange={e => setGrade(e.target.value)} />
      {invalid && <p id="grade-error" className="form-error">Nhập điểm từ 0 đến 10, tối đa hai chữ số thập phân.</p>}
      <Label htmlFor="grade-comment">Nhận xét</Label><textarea id="grade-comment" maxLength={5000} value={comment} disabled={mutation.isPending} onChange={e => setComment(e.target.value)} />
      {restored && dirty && !mutation.isSuccess && <p role="status" className="metadata">Đã khôi phục phần chấm chưa lưu.</p>}
      {stale && <div role="alert" className="form-error"><p>Bản chấm đã được cập nhật ở nơi khác. Lưu nháp sẽ ghi đè bản mới nhất.</p><Button type="button" variant="outline" onClick={applyLatest}>Dùng bản mới nhất</Button></div>}
      <ErrorMessage error={mutation.error} />
    </form>
    <div className="assignment-grade-actions"><Button variant="outline" type="submit" form={formId} disabled={mutation.isPending || invalid || (grade.trim() === '' && !comment.trim())}>{mutation.isPending ? 'Đang gửi…' : 'Lưu nháp'}</Button>
    <Confirm primary label="Công bố điểm" description="Sinh viên sẽ thấy điểm và nhận xét này. Sau khi công bố, muốn sửa phải tạo bản chấm mới." disabled={!latest || latest.status !== 'draft' || changed || invalid || mutation.isPending} action={() => request(`/grade-revisions/${latest!.revision_id}/publish`, { grade: latest!.grade, comment: latest!.comment })} />
    </div>
    {mutation.isSuccess && latest?.status === 'draft' && <p role="status">Đã lưu nháp.</p>}
    </section><section><h3 className="section-title">Lịch sử bản chấm</h3><ul className="submission-list">{version.revisions.map(r => <li className="submission-card" key={r.revision_id}><p>Bản {r.revision_no} · {r.status === 'draft' ? 'Nháp' : 'Đã công bố'}: {r.grade == null ? '—' : formatScore(r.grade)}{r.published_at && ` · ${date(r.published_at)}`}</p><p className="assignment-content">{r.comment}</p><p className="assignment-content">Tiêu chí chấm: {r.criteria_snapshot}</p></li>)}</ul></section>
  </div></section>;
}
export function LecturerDetail({ item }: { item: Assignment }) {
  const userId = useUserId();
  const [dirty, setDirty] = useState(false);
  const [selected, setSelectedState] = useState(() => readJson(selectionKey(userId, item.id), isSelection));
  const setSelected = (next: { studentId: string; versionId: string }) => {
    // Leaving a form after "Bỏ phần chấm chưa lưu?" discards its stored draft too.
    if (selected && dirty && selected.versionId !== next.versionId) sessionStorage.removeItem(draftKey(userId, selected.versionId));
    sessionStorage.setItem(selectionKey(userId, item.id), JSON.stringify(next));
    setSelectedState(next);
  };
  const query = useQuery({ queryKey: ['assignments', item.id, 'roster'], queryFn: () => apiFetch<Student[]>(`/assignments/${item.id}/submissions`), retry: false });
  useRefusalWatch();
  const blocked = errorBlocks(query);
  const student = blocked ? undefined : query.data?.find(s => s.student.id === selected?.studentId);
  return <>
    {query.isPending && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải…</p>}<ErrorMessage error={query.error} retry={() => void query.refetch()} />
    {!blocked && query.data && <div className="assignment-table" role="region" aria-label="Bài nộp của sinh viên" tabIndex={0}><table className="admin-table"><thead><tr><th>Họ tên</th><th>Lần nộp</th><th>Nộp lúc</th><th>Điểm</th></tr></thead><tbody>{query.data.map(s => {
      const last = s.versions.at(-1);
      return <tr key={s.student.id}><td><Button variant="ghost" className="student-link" disabled={!last} onClick={() => { if (selected?.studentId === s.student.id && selected.versionId === last!.id) return; if (!dirty || window.confirm('Bỏ phần chấm chưa lưu?')) { setDirty(false); setSelected({ studentId: s.student.id, versionId: last!.id }); } }}>{s.student.full_name}</Button></td><td>{s.versions.length}</td><td>{last ? <>{date(last.submitted_at)} {last.is_late && <StatusPill tone="warn" icon="clock">Nộp muộn</StatusPill>}</> : 'Chưa nộp'}</td><td>{s.latest_grade ? <StatusPill tone={s.latest_grade.status === 'published' ? 'ok' : 'neutral'} icon={s.latest_grade.status === 'published' ? 'check' : 'clipboard'}>{s.latest_grade.status === 'draft' ? 'Nháp' : 'Đã công bố'}: {s.latest_grade.grade == null ? '—' : `${formatScore(s.latest_grade.grade)}/10`}</StatusPill> : last ? 'Chưa chấm' : <><span aria-hidden="true">—</span><span className="sr-only">Không có bài để chấm</span></>}</td></tr>;
    })}</tbody></table></div>}
    {student && selected && <section className="assignment-blocks"><h3 className="section-title">{student.student.full_name}</h3><div><Label htmlFor="submission-version">Phiên bản bài nộp</Label><select id="submission-version" value={selected.versionId} onChange={e => { if (!dirty || window.confirm('Bỏ phần chấm chưa lưu?')) { setDirty(false); setSelected({ ...selected, versionId: e.target.value }); } }}>{student.versions.map(v => <option key={v.id} value={v.id}>Lần {v.version_no}</option>)}</select></div><Grading key={selected.versionId} item={item} onDirty={setDirty} versionId={selected.versionId} /></section>}
  </>;
}
