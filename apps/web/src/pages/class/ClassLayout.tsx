import { reconcileAssignmentRole } from '@/features/assignments/cache';
import { reconcileMaterialRole } from '@/features/materials';
import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, NavLink, Outlet, useLocation, useOutletContext, useParams } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import type { ClassDetail, Me } from '@/api/types';
import { homePath, isUnauthorized, useMe } from '@/features/auth';
import { LoginRedirect, RetryError, StaleNotice } from '@/components/feedback';
import { formatTerm } from '../Classes';
import { PageBand } from '@/components/PageBand';
import { useQuestions } from '@/features/questions/api';

export interface ClassOutletContext { classroom: ClassDetail; me: Me }

/** Lecturer: number of unanswered questions on the "Hỏi đáp" tab. */
function OpenCount({ classId }: { classId: string }) {
  const open = useQuestions(classId, 'open');
  const count = open.data?.length ?? 0;
  return count > 0 ? <span className="tab-count" aria-label={`, ${count} câu chưa trả lời`}>{count}</span> : null;
}

export function ClassLayout() {
  const { classId = '' } = useParams();
  const me = useOutletContext<Me>();
  const client = useQueryClient();
  const classroom = useQuery({ queryKey: ['class', classId], queryFn: async () => { const data = await apiFetch<ClassDetail>(`/classes/${classId}`); reconcileAssignmentRole(client, data.id, data.role); reconcileMaterialRole(client, data.id, data.role); return data; }, retry: false });
  const account = useMe();
  const shellNotice = account.isError; // The app shell already shows the same notice.
  // Class data older than the account must match its latest membership: a lecturer demoted to
  // student (or removed) must not keep the lecturer view. Reload the class; until then hide it.
  const roleNow = me.classes.find(c => c.class_id === classId)?.role;
  const outdatedRole = classroom.data !== undefined && classroom.data.role !== roleNow && classroom.dataUpdatedAt < account.dataUpdatedAt;
  const { refetch } = classroom;
  useEffect(() => { if (outdatedRole) void refetch(); }, [outdatedRole, refetch]);
  // Narrow screens scroll the tab row: keep the current section in view.
  const { pathname } = useLocation();
  useEffect(() => { document.querySelector('.class-tabs [aria-current]')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' }); }, [pathname, classroom.isSuccess]);
  useRefusalWatch();
  const blocking = errorBlocks(classroom) || (outdatedRole && classroom.isError);
  if (isUnauthorized(classroom.error)) return <LoginRedirect />;
  const back = classroom.data ? classroom.data.role === 'lecturer' ? '/giang-day' : '/hoc' : me.classes.find(c => c.class_id === classId)?.role === 'lecturer' ? '/giang-day' : homePath(me);
  const backLink = <Link to={back}><span aria-hidden="true">← </span>Lớp của tôi</Link>;
  if (blocking && classroom.error instanceof ApiError && classroom.error.status === 404) return <div className="state-panel"><p role="alert">Không tìm thấy lớp hoặc bạn không có quyền xem.</p>{backLink}</div>;
  if (blocking) return <RetryError homeTo={back} retry={() => void classroom.refetch()} />;
  if (classroom.isPending || outdatedRole) return <p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải lớp…</p>;
  const data = classroom.data;
  if (!data) return <RetryError homeTo={back} retry={() => void classroom.refetch()} />;
  return <div className="lesson-page" aria-busy={classroom.isFetching}>
    <PageBand eyebrow={backLink} title={data.course_name} meta={`${data.code} · ${formatTerm(data.term)}${data.lecturers?.length ? ` · Giảng viên: ${data.lecturers.join(', ')}` : ''}`}>
    <nav aria-label="Nội dung lớp" className="class-tabs">
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}`} end>Bài học</NavLink>
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/bai-tap`}>Bài tập</NavLink>
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/luyen-tap`}>Luyện tập</NavLink>
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/tien-do`}>Tiến độ</NavLink>
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/hoi-dap`}>Hỏi đáp{data.role === 'lecturer' && <OpenCount classId={data.id} />}</NavLink>
      <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/ghi-chu`}>Ghi chú</NavLink>
      {data.role === 'lecturer' && <NavLink className="nav-link shrink-0 whitespace-nowrap" to={`/lop/${classId}/bang-diem`}>Bảng điểm</NavLink>}
    </nav>
    </PageBand><div className="page-body">{classroom.isError && !shellNotice && <StaleNotice retry={() => void classroom.refetch()} />}<Outlet context={{ classroom: data, me } satisfies ClassOutletContext} /></div>
  </div>;
}
