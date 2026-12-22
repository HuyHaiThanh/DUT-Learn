import { queryOptions, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { Icon } from '@/components/icons';
import './lecturer.css';

/** UX8: GET /classes/{id}/workbench (lecturers of the class). */
export interface WorkbenchData {
  ungraded: { assignment_id: string; title: string; count: number }[];
  open_questions: number; ai_drafts: number; open_reports: number;
  materials: { material_id: string; title: string; status: 'ready' | 'failed' }[];
  week: { active_students: number; students: number; tutor_questions: number; insufficient: number; answered: number; wrong_feedback: number | null };
  gaps: { material_id: string | null; title: string; count: number }[];
}

export const workbenchQuery = (classId: string) => queryOptions({ queryKey: ['workbench', classId], queryFn: () => apiFetch<WorkbenchData>(`/classes/${classId}/workbench`), retry: false });
export function useWorkbench(classId: string) {
  return useQuery(workbenchQuery(classId));
}

interface Task { key: string; text: string; to: string; tone: 'bad' | 'warn' | 'info' }

export function tasksOf(classId: string, data: WorkbenchData | undefined): Task[] {
  if (!data || !Array.isArray(data.ungraded)) return [];
  const tasks: Task[] = data.ungraded.map(u => ({ key: `g-${u.assignment_id}`, text: `${u.count} bài nộp chưa chấm · ${u.title}`, to: `/lop/${classId}/bai-tap/${u.assignment_id}`, tone: 'warn' }));
  if (data.open_questions) tasks.push({ key: 'q', text: `${data.open_questions} câu hỏi của sinh viên chưa trả lời`, to: `/lop/${classId}/hoi-dap`, tone: 'warn' });
  if (data.open_reports) tasks.push({ key: 'r', text: `${data.open_reports} báo lỗi câu luyện tập chưa xử lý`, to: `/lop/${classId}/luyen-tap`, tone: 'bad' });
  if (data.ai_drafts) tasks.push({ key: 'a', text: `${data.ai_drafts} câu luyện tập AI đề xuất chờ duyệt`, to: `/lop/${classId}/luyen-tap`, tone: 'info' });
  for (const m of data.materials) tasks.push({ key: `m-${m.material_id}`, text: m.status === 'failed' ? `Học liệu xử lý lỗi · ${m.title}` : `Học liệu sẵn sàng, chưa công bố · ${m.title}`, to: `/lop/${classId}`, tone: m.status === 'failed' ? 'bad' : 'info' });
  return tasks;
}

/** What is waiting in a class, counted in items (bài, câu hỏi…) rather than in kinds of task. */
export function waitingOf(data: WorkbenchData | undefined): { total: number; label: string } {
  if (!data || !Array.isArray(data.ungraded)) return { total: 0, label: '' };
  const parts: [number, string][] = [
    [data.ungraded.reduce((sum, u) => sum + u.count, 0), 'bài chưa chấm'], [data.open_questions, 'câu hỏi chưa trả lời'],
    [data.open_reports, 'báo lỗi câu luyện tập'], [data.ai_drafts, 'câu AI chờ duyệt'], [data.materials.length, 'học liệu cần xem'],
  ];
  const waiting = parts.filter(([count]) => count > 0);
  return { total: waiting.reduce((sum, [count]) => sum + count, 0), label: waiting.map(([count, text]) => `${count} ${text}`).join(' · ') };
}

const percent = (part: number, whole: number) => whole ? `${Math.round((part / whole) * 100)}%` : '—';

export function Workbench({ classId }: { classId: string }) {
  const query = useWorkbench(classId);
  const data = query.data && Array.isArray(query.data.ungraded) ? query.data : undefined;
  if (query.isPending) return <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải việc cần xử lý…</p>;
  if (!data) return null;
  const tasks = tasksOf(classId, data);
  const week = data.week;
  return <section className="workbench" aria-labelledby="workbench-heading">
    <h2 id="workbench-heading" className="section-title">Việc cần xử lý</h2>
    {tasks.length ? <ul className="workbench-tasks" aria-label="Danh sách việc cần xử lý">{tasks.map(t => <li key={t.key} className={`task-${t.tone}`}><span>{t.text}</span><Link to={t.to}>Xử lý<span className="sr-only">: {t.text}</span></Link></li>)}</ul>
      : <p className="state-panel">Không có việc tồn đọng. <Icon name="check" /></p>}
    <div className="workbench-week" aria-label="Tóm tắt 7 ngày qua">
      <div><strong>{week.active_students}/{week.students}</strong><span>sinh viên hoạt động (7 ngày)</span></div>
      <div><strong>{week.tutor_questions}</strong><span>câu hỏi trợ giảng</span></div>
      <div><strong>{percent(week.insufficient, week.tutor_questions)}</strong><span>thiếu căn cứ</span></div>
      <div><strong>{week.wrong_feedback ?? '—'}</strong><span>{week.wrong_feedback === null ? 'phản hồi “chưa đúng” (ẩn khi dưới 3 người đánh giá)' : 'phản hồi “chưa đúng”'}</span></div>
    </div>
    <div className="workbench-tools">
      <article className="info-card"><h3 className="row-title"><Icon name="clipboard" /> Đề xuất câu luyện tập từ học liệu</h3><p className="metadata">AI soạn câu nháp từ khoảng trang bạn chọn; bạn duyệt từng câu trước khi công bố.</p><Link to={`/lop/${classId}/luyen-tap`}>Mở Luyện tập</Link></article>
      <article className="info-card"><h3 className="row-title"><Icon name="alert" /> Câu trợ giảng chưa trả lời được</h3>
        {data.gaps.length ? <><p className="metadata">{week.insufficient} câu thiếu căn cứ trong 7 ngày. Học liệu hay bị hỏi mà chưa đủ nội dung:</p><ul>{data.gaps.map(g => <li key={g.material_id ?? 'none'}>{g.title}: {g.count} câu</li>)}</ul></>
          : <p className="metadata">Tuần này trợ giảng chưa gặp câu nào thiếu căn cứ.</p>}
        <p className="metadata">Chỉ hiện số đếm; không hiển thị nội dung câu hỏi của sinh viên.</p></article>
    </div>
  </section>;
}

/** Compact line for the lecturer home page. */
export function WorkbenchCount({ classId }: { classId: string }) {
  const query = useWorkbench(classId);
  if (!query.data) return null;
  const { total, label } = waitingOf(query.data);
  return <span className={total ? 'new-dot waiting-count' : 'metadata'}>{total ? label : 'Không có việc tồn đọng'}</span>;
}
