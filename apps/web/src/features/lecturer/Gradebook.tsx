import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import { RetryError } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import './lecturer.css';

export interface GradebookData {
  assignments: { id: string; title: string; due_at: string | null; status: 'published' | 'closed' }[];
  rows: {
    user_id: string; full_name: string; email: string; student_code: string;
    cells: { assignment_id: string; status: 'not_submitted' | 'submitted' | 'graded'; is_late: boolean; grade: number | null; draft_grade: number | null; version_no: number | null }[];
    practice_attempted: number; practice_mcq_correct_last: number; practice_mcq_attempted: number;
  }[];
}

const STATUS: Record<GradebookData['rows'][number]['cells'][number]['status'], string> = { not_submitted: 'Chưa nộp', submitted: 'Chưa chấm', graded: 'Đã chấm' };
const grade = (value: number | null) => value === null ? '' : value.toLocaleString('vi-VN', { maximumFractionDigits: 2 });

/** UX8: students × assignments; no ranking, no total column (T23). */
export function Gradebook({ classId }: { classId: string }) {
  const query = useQuery({ queryKey: ['gradebook', classId], queryFn: () => apiFetch<GradebookData>(`/classes/${classId}/gradebook`), retry: false });
  const [drafts, setDrafts] = useState(false);
  const data = query.data && Array.isArray(query.data.rows) ? query.data : undefined;
  const csv = `/api/classes/${classId}/gradebook.csv${drafts ? '?include_drafts=true' : ''}`;
  return <section className="gradebook" aria-labelledby="gradebook-heading">
    <div className="admin-heading"><h2 id="gradebook-heading" className="section-title" data-page-title="">Bảng điểm</h2>
      <div className="practice-actions">
        <label className="gradebook-drafts"><input type="checkbox" checked={drafts} onChange={e => setDrafts(e.target.checked)} /> Kèm cột điểm nháp (chưa công bố)</label>
        <Button asChild><a href={csv} download>Xuất CSV</a></Button>
      </div>
    </div>
    <p className="metadata">Điểm là điểm đã công bố cho sinh viên; điểm nháp chỉ bạn thấy. Bảng không xếp hạng sinh viên.</p>
    {query.isPending ? <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải bảng điểm…</p>
      : query.isError ? <><p role="alert" className="form-error">{query.error instanceof ApiError ? query.error.message : 'Không thể tải bảng điểm.'}</p><RetryError retry={() => void query.refetch()} /></>
      : !data?.rows.length ? <p className="state-panel">Lớp chưa có sinh viên.</p>
      : <div className="gradebook-scroll" tabIndex={0} role="region" aria-label="Bảng điểm, cuộn ngang để xem thêm cột">
        <table className="gradebook-table">
          <thead><tr><th scope="col" className="sticky-col">Sinh viên</th>{data.assignments.map(a => <th scope="col" key={a.id}><Link to={`/lop/${classId}/bai-tap/${a.id}`}>{a.title}</Link></th>)}<th scope="col">Luyện tập</th></tr></thead>
          <tbody>{data.rows.map(r => <tr key={r.user_id}>
            <th scope="row" className="sticky-col"><span className="row-title">{r.full_name}</span><span className="metadata">{r.student_code || r.email}</span></th>
            {r.cells.map(c => <td key={c.assignment_id} className={`cell-${c.status}`}>
              <Link to={`/lop/${classId}/bai-tap/${c.assignment_id}`} aria-label={`${r.full_name}, ${data.assignments.find(a => a.id === c.assignment_id)?.title ?? ''}: ${c.grade !== null ? `điểm ${grade(c.grade)}` : STATUS[c.status]}${c.is_late ? ', nộp muộn' : ''}`}>
                <strong>{c.grade !== null ? grade(c.grade) : '—'}</strong>
                <span className="metadata">{c.status === 'graded' ? 'Đã chấm' : STATUS[c.status]}{c.is_late ? ' · muộn' : ''}</span>
                {c.draft_grade !== null && <span className="metadata">Nháp: {grade(c.draft_grade)}</span>}
              </Link>
            </td>)}
            <td><span>{r.practice_mcq_correct_last}/{r.practice_mcq_attempted} đúng</span><span className="metadata">{r.practice_attempted} câu đã làm</span></td>
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}
