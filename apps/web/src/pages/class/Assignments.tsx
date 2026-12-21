import { useQuery } from '@tanstack/react-query';
import { Link, useOutletContext, useParams } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import { AssignmentEditor, Confirm, date, ErrorMessage, AssignmentStatus, DeadlinePill, request, type Assignment } from '@/features/assignments/shared';
import { Icon } from '@/components/icons';
import { StatusPill } from '@/components/StatusPill';
import { LecturerDetail } from '@/features/assignments/LecturerDetail';
import { StudentDetail } from '@/features/assignments/StudentDetail';
import type { ClassOutletContext } from './ClassLayout';
import '@/features/assignments/assignments.css';
import { ConfirmAction } from '@/features/crud';
import { AssignmentFilesEditor, FileLinks } from '@/features/assignments/files';

export function Assignments() {
  const { classroom } = useOutletContext<ClassOutletContext>();
  const params = useParams();
  const assignmentId = params['*']?.split('/')[0];
  return <section className="assignments-section">{assignmentId ? <Detail key={assignmentId} id={assignmentId} classroom={classroom} /> : <List classroom={classroom} />}</section>;
}
function List({ classroom }: Pick<ClassOutletContext, 'classroom'>) {
  const lecturer = classroom.role === 'lecturer';
  const query = useQuery({ queryKey: ['assignments', classroom.id, 'list', classroom.role], queryFn: () => apiFetch<Assignment[]>(`/classes/${classroom.id}/assignments`), retry: false });
  useRefusalWatch();
  const blocked = errorBlocks(query);
  return <><div className="admin-heading"><h2 className="section-title" data-page-title="">Bài tập</h2>{lecturer && <AssignmentEditor classId={classroom.id} lessons={classroom.lessons} />}</div>
    {query.isPending && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải…</p>}<ErrorMessage error={query.error} retry={() => void query.refetch()} />
    {!blocked && query.data && (query.data.length ? <ul className="list-panel">{query.data.filter(item => lecturer || item.status !== 'draft').map(item => <li key={item.id}>
      <span className="feature-icon icon-warn"><Icon name="clipboard" /></span><h3 className="row-title"><Link to={`/lop/${classroom.id}/bai-tap/${item.id}`}>{item.title}</Link></h3><p className="metadata">Hạn nộp: {date(item.due_at)}</p><AssignmentStatus item={item} />
      {lecturer ? <><p>Số bài đã nộp: {item.submission_count}</p><div className="assignment-actions"><Confirm label={item.status === 'draft' ? 'Công bố' : item.status === 'published' ? 'Đóng nộp bài' : 'Mở lại'} description={item.title} action={() => request(`/assignments/${item.id}`, { status: item.status === 'published' ? 'closed' : 'published' }, 'PATCH')} />
        {item.status === 'draft' && item.submission_count === 0 && <ConfirmAction label="Xóa bài nháp" name={item.title} description={`Xóa vĩnh viễn bài tập “${item.title}”? Chỉ xóa được bản nháp chưa có bài nộp.`} action={() => request(`/assignments/${item.id}`, undefined, 'DELETE')} queryKeys={[[ 'assignments' ]]} />}
        <Link to={`/lop/${classroom.id}/bai-tap/${item.id}`}>Xem bài nộp</Link></div></> : <><div className="assignment-actions"><DeadlinePill item={item} /><StatusPill tone={item.my_versions ? 'ok' : 'warn'} icon={item.my_versions ? 'check' : 'clock'}>{item.my_versions ? item.my_is_late ? 'Nộp muộn' : `Đã nộp ${item.my_versions} lần` : 'Chưa nộp'}</StatusPill>{item.my_grade_published && <StatusPill tone="ok" icon="check">Đã chấm</StatusPill>}{(item.files?.length ?? 0) > 0 && <span className="metadata">{item.files!.length} tệp đề</span>}</div></>}
    </li>)}</ul> : <p className="state-panel">{lecturer ? 'Chưa có bài tập. Chọn “Tạo bài tập” để bắt đầu.' : 'Giảng viên chưa giao bài tập nào.'}</p>)}
  </>;
}
function Detail({ id, classroom }: { id: string } & Pick<ClassOutletContext, 'classroom'>) {
  const query = useQuery({ queryKey: ['assignments', classroom.id, 'detail', classroom.role, id], queryFn: () => apiFetch<Assignment & { class_id: string }>(`/assignments/${id}`), retry: false });
  if (query.isPending) return <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải…</p>;
  if (query.isError) return <ErrorMessage error={query.error} retry={() => void query.refetch()} />;
  const item = query.data;
  if ((classroom.role === 'student' && item.status === 'draft') || item.class_id !== classroom.id) return <p role="alert" className="state-panel">Không tìm thấy bài tập.</p>;
  const overdue = item.due_at !== null && new Date(item.due_at).getTime() < Date.now();
  return <><Link to={`/lop/${classroom.id}/bai-tap`}>← Bài tập</Link><div className="admin-heading"><h2 className="section-title" data-page-title="">{item.title}</h2>{classroom.role === 'lecturer' && <AssignmentEditor classId={classroom.id} lessons={classroom.lessons} item={item} />}</div>
    <section className="assignment-info"><p>Hạn nộp: {date(item.due_at)}</p><div className="assignment-actions"><AssignmentStatus item={item} />{overdue && (classroom.role === 'lecturer' ? <StatusPill tone="bad" icon="clock">Đã quá hạn</StatusPill> : <DeadlinePill item={item} />)}</div>{overdue && item.status === 'published' && classroom.role !== 'lecturer' && <p className="metadata">Bạn vẫn nộp được; lần nộp sau hạn được ghi là nộp muộn.</p>}<div className="assignment-info-grid"><section className="info-card"><h3 className="section-title">Hướng dẫn</h3><p className="assignment-content">{item.instructions}</p></section><section className="info-card"><h3 className="section-title">Tiêu chí chấm</h3><p className="assignment-content">{item.criteria}</p></section></div>{classroom.role !== 'lecturer' && <FileLinks files={item.files} base="assignment-files" label="Tệp đề" />}</section>
    {classroom.role === 'lecturer' && <AssignmentFilesEditor assignmentId={item.id} files={item.files ?? []} closed={item.status === 'closed'} />}
    {classroom.role === 'lecturer' ? <LecturerDetail item={item} /> : <StudentDetail item={item} />}
  </>;
}
