import { reconcileAssignmentRole } from '@/features/assignments/cache';
import { isNewMaterial, reconcileMaterialRole, type Material } from '@/features/materials';
import { useState } from 'react';
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useOutletContext } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import type { ClassRole, ClassSummary, Me } from '@/api/types';
import { homePath, isUnauthorized } from '@/features/auth';
import { Chevron, Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { PageBand } from '@/components/PageBand';
import { DeadlinePill, isUrgent, type Assignment } from '@/features/assignments/shared';
import { formatShortDateTime } from '@/lib/datetime';
import { LoginRedirect, RetryError } from '@/components/feedback';
import { ContinueReadingSection } from '@/features/tutor/ReadingProgress';
import { waitingOf, workbenchQuery, WorkbenchCount } from '@/features/lecturer/Workbench';

/** Format the known term convention, preserving other server labels. */
export function formatTerm(term: string): string {
  const m = /^(\d{4})-(\d{4})\.(\d)$/.exec(term);
  return m ? `Học kỳ ${m[3]}, ${m[1]}–${m[2]}` : term;
}

/** Use the final word only when it is a name rather than an account number. */
export function greetingName(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  const last = words.at(-1) ?? '';
  return /^\p{L}+$/u.test(last) && words.length > 1 ? last : fullName.trim();
}

/** /classes lists open classes only; /auth/me also keeps closed ones. */
function sameMemberships(rows: ClassSummary[], memberships: Me['classes']): boolean {
  const key = (id: string, role: ClassRole) => `${id}:${role}`;
  const known = new Set(memberships.map(m => key(m.class_id, m.role)));
  return rows.every(c => known.has(key(c.id, c.role)));
}

const DAY = 86_400_000;
export function dueWithin(due: string, days: number, now = Date.now()): boolean {
  const left = new Date(due).getTime() - now;
  return left >= 0 && left <= days * DAY;
}

/** Calendar-day label for a deadline: hôm nay, ngày mai, or the weekday (the date follows it). */
export function dueDayLabel(due: string, now = new Date()): string {
  const day = new Date(due);
  const start = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const diff = Math.round((start(day) - start(now)) / DAY);
  if (diff < 0) return 'đã quá hạn';
  if (diff === 0) return 'hôm nay';
  if (diff === 1) return 'ngày mai';
  return day.getDay() === 0 ? 'Chủ nhật' : `thứ ${day.getDay() + 1}`;
}

export function todayLine(dueSoon: number, fresh: number): string | null {
  const parts = [dueSoon && `${dueSoon} bài đến hạn trong 7 ngày`, fresh && `${fresh} học liệu mới`].filter(Boolean);
  return parts.length ? `Hôm nay: ${parts.join(', ')}.` : null;
}

const RESULTS_SHOWN = 4;
/** Graded work, latest hand-in first (the list has no publication time); the rest stays behind a button. */
function RecentResults({ items }: { items: { a: Assignment; classRow: ClassSummary }[] }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const time = (a: Assignment) => a.my_last_submitted_at ? new Date(a.my_last_submitted_at).getTime() : 0;
  const sorted = [...items].sort((x, y) => time(y.a) - time(x.a));
  return <section className="info-card"><h2>Vừa có kết quả</h2>{(all ? sorted : sorted.slice(0, RESULTS_SHOWN)).map(({ a, classRow }) => <Link className="result-link" key={a.id} to={`/lop/${classRow.id}/bai-tap/${a.id}`}><span>{a.title} — Đã có điểm<span className="metadata">{classRow.course_name}</span></span><Chevron /></Link>)}
    {sorted.length > RESULTS_SHOWN && <Button variant="ghost" aria-expanded={all} onClick={() => setAll(!all)}>{all ? 'Thu gọn' : `Xem tất cả (${sorted.length})`}</Button>}</section>;
}

function ClassProgress({ value }: { value: { opened: number; total: number } | null }) {
  if (!value || !value.total) return null;
  return <span className="class-progress"><span className="progress-track" aria-hidden="true"><span style={{ width: `${Math.round(value.opened / value.total * 100)}%` }} /></span><span className="metadata">Đã mở {value.opened}/{value.total} học liệu</span></span>;
}

export function Classes({ role }: { role: ClassRole }) {
  const me = useOutletContext<Me>();
  const client = useQueryClient();
  const classes = useQuery({ queryKey: ['classes', me.id], queryFn: async () => {
    const data = await apiFetch<ClassSummary[]>('/classes');
    data.forEach(row => (reconcileAssignmentRole(client, row.id, row.role), reconcileMaterialRole(client, row.id, row.role)));
    // The class list is fresher than the shell's /auth/me; refresh it when memberships differ.
    if (!sameMemberships(data, me.classes)) void client.invalidateQueries({ queryKey: ['me'] });
    return data;
  }, retry: false });
  const rows = classes.data?.filter(c => c.role === role && c.status === 'open') ?? [];
  const assignments = useQueries({ queries: role === 'student' ? rows.map(c => ({ queryKey: ['assignments', c.id, 'list', c.role], queryFn: () => apiFetch<Assignment[]>(`/classes/${c.id}/assignments`), retry: false as const })) : [] });
  const materials = useQueries({ queries: role === 'student' ? rows.map(c => ({ queryKey: ['materials', c.id, c.role], queryFn: () => apiFetch<Material[]>(`/classes/${c.id}/materials`), retry: false as const })) : [] });
  const benches = useQueries({ queries: role === 'lecturer' ? rows.map(c => workbenchQuery(c.id)) : [] });
  useRefusalWatch();
  if (isUnauthorized(classes.error)) return <LoginRedirect />;
  const pending = assignments.flatMap((q, index) => (errorBlocks(q) ? [] : q.data ?? []).filter(a => a.status === 'published' && !a.my_versions).map(a => ({ a, classRow: rows[index] })))
    .sort((x, y) => (x.a.due_at ? new Date(x.a.due_at).getTime() : Infinity) - (y.a.due_at ? new Date(y.a.due_at).getTime() : Infinity));
  const graded = assignments.flatMap((q, index) => (errorBlocks(q) ? [] : q.data ?? []).filter(a => a.my_grade_published).map(a => ({ a, classRow: rows[index] })));
  // Lecturers: most waiting work first, once every class has answered, so cards move at most once while loading.
  const waiting = (index: number) => benches[index] && !errorBlocks(benches[index]) ? waitingOf(benches[index].data).total : 0;
  const cards = rows.map((c, index) => ({ c, index }));
  if (role === 'lecturer' && benches.every(q => !q.isPending)) cards.sort((x, y) => waiting(y.index) - waiting(x.index));
  const progress = (index: number) => { const q = materials[index]; if (!q || errorBlocks(q) || !q.data) return null; const items = q.data.filter(m => m.active_version_id); return { opened: items.filter(m => m.opened).length, total: items.length, fresh: items.filter(m => isNewMaterial(m)).length }; };
  const today = role === 'student' ? todayLine(pending.filter(p => p.a.due_at && dueWithin(p.a.due_at, 7)).length, rows.reduce((sum, _row, index) => sum + (progress(index)?.fresh ?? 0), 0)) : null;
  const memberships = me.classes.filter(m => m.role === role);
  const allClosed = memberships.length > 0 && memberships.every(m => !classes.data?.some(c => c.id === m.class_id && c.status === 'open'));
  const terms = [...new Set(rows.map(c => c.term))];
  const givenName = greetingName(me.full_name);
  return <>
    <PageBand title={role === 'student' ? `Chào ${givenName}` : 'Lớp phụ trách'} actions={today ? <p className="today-line">{today}</p> : undefined} pageTitle={role === 'student' ? 'Học tập' : 'Giảng dạy'} meta={terms.length > 0 ? terms.map(formatTerm).join(' · ') : undefined} aside={role === 'student' ? <ContinueReadingSection userId={me.id} /> : undefined} />
    <div className={`page-body${role === 'student' ? ' dashboard-grid' : ''}`}><div>
    {role === 'student' && !classes.isError && <section className="dashboard-tasks" aria-labelledby="tasks-heading" data-tour="tasks"><h2 id="tasks-heading" className="section-title">Việc cần làm</h2>
      {assignments.some(q => isUnauthorized(q.error)) && <LoginRedirect />}
      {classes.isPending || assignments.some(q => q.isPending) ? <p className="state-panel" role="status"><span className="spinner" aria-hidden="true" />Đang tải bài tập…</p> : assignments.some(q => q.isError) ? <RetryError retry={() => { assignments.forEach(q => { if (q.isError) void q.refetch(); }); }} /> : assignments.some(q => q.data?.some(a => a.status === 'published' && !a.my_versions)) ? <div className="task-list">{pending.map(({ a, classRow }) => <Link className="task-row" key={a.id} to={`/lop/${classRow.id}/bai-tap/${a.id}`}><span className={`feature-icon ${isUrgent(a.due_at) ? 'icon-warn' : 'icon-sky'}`}><Icon name="clipboard" /></span><span><strong>{a.title}</strong><span className="metadata">{classRow.course_name} · chưa nộp{a.due_at && ` · ${dueDayLabel(a.due_at)}, hạn ${formatShortDateTime(a.due_at)}`}</span></span><DeadlinePill item={a} /></Link>)}</div> : <p className="state-panel">Không có bài tập nào đang chờ nộp.</p>}
    </section>}
    <section aria-labelledby="classes-heading" aria-busy={classes.isFetching}>
      <h2 id="classes-heading" className="section-title" data-tour="classes">{role === 'student' ? 'Lớp đang học' : 'Lớp đang giảng dạy'}</h2>
      {classes.isPending ? <div className="state-panel" role="status"><span className="spinner" aria-hidden="true" />Đang tải danh sách lớp…</div> : classes.isError ? <RetryError homeTo={homePath(me)} retry={() => void classes.refetch()} /> : rows.length ? <div className="class-cards">{cards.map(({ c, index }) => <article className="class-card" key={c.id}><Link className="class-row" to={`/lop/${encodeURIComponent(c.id)}`}>
        <span className="feature-icon icon-sky"><Icon name="book" /></span><span className="class-copy"><span className="row-title">{c.course_name}{role === 'student' && (progress(index)?.fresh ?? 0) > 0 && <span className="new-dot">{progress(index)!.fresh} mới</span>}</span><span className="metadata">{c.code} · {formatTerm(c.term)}{role === 'lecturer' && ' · vai trò giảng viên'}</span>{role === 'lecturer' && <WorkbenchCount classId={c.id} />}{role === 'student' && <ClassProgress value={progress(index)} />}</span><span className="class-enter">Vào lớp <Chevron /></span>
      </Link>{role === 'lecturer' && <nav className="class-shortcuts" aria-label={`Liên kết nhanh ${c.code}`}>{[['', 'Bài học'], ['/bai-tap', 'Bài tập'], ['/luyen-tap', 'Luyện tập'], ['/tien-do', 'Tiến độ'], ['/bang-diem', 'Bảng điểm']].map(([path, label]) => <Link key={path} to={`/lop/${c.id}${path}`}>{label}</Link>)}</nav>}</article>)}</div> : <div className="state-panel"><h3>{allClosed ? 'Các lớp của bạn đã kết thúc.' : role === 'student' ? 'Bạn chưa được ghi danh lớp nào' : 'Bạn chưa được phân công lớp nào'}</h3><p>Vui lòng liên hệ giảng viên hoặc quản trị viên để được hỗ trợ.</p></div>}
      {role === 'student' && <p className="class-note">Không thấy lớp của bạn? Liên hệ giảng viên phụ trách để được ghi danh.</p>}
    </section>
    </div>{role === 'student' && <aside className="dashboard-aside"><section className="info-card"><h2>Trợ giảng của bạn</h2><ul className="tutor-principles"><li><Icon name="shield" />Chỉ trả lời từ học liệu giảng viên đã công bố</li><li><Icon name="book" />Bấm trích dẫn để mở đúng đoạn trong giáo trình</li><li><Icon name="alert" />Nói rõ khi học liệu không đủ căn cứ</li></ul></section>
      <RecentResults items={graded} />
    </aside>}</div>
  </>;
}
