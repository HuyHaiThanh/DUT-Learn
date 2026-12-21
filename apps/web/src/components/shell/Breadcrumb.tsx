import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { Link, matchPath, useLocation } from 'react-router-dom';
import type { ClassSummary, Me } from '@/api/types';
import { homePath } from '@/features/auth';

const SECTION: Record<string, string> = { 'bai-tap': 'Bài tập', 'luyen-tap': 'Luyện tập', 'tien-do': 'Tiến độ', 'hoi-dap': 'Hỏi đáp', 'ghi-chu': 'Ghi chú', 'bang-diem': 'Bảng điểm' };

/** "Học tập › KTLT-01 › Bài tập": where the page sits, from the route and the class list. */
export function Breadcrumb({ me }: { me: Me }) {
  const { pathname } = useLocation();
  const match = matchPath('/lop/:classId/*', pathname);
  const classId = match?.params.classId;
  // Same query as the search palette: the class list, not the class page's own query.
  const classes = useQuery({ queryKey: ['palette', 'classes', me.id], queryFn: () => apiFetch<ClassSummary[]>('/classes'), enabled: !!classId, staleTime: 60_000, retry: false });
  if (!classId) return null;
  const classroom = { data: classes.data?.find(c => c.id === classId) };
  const role = me.classes.find(c => c.class_id === classId)?.role;
  const section = match?.params['*']?.split('/')[0] ?? '';
  const crumbs: { label: string; to?: string }[] = [{ label: role === 'lecturer' ? 'Giảng dạy' : 'Học tập', to: role === 'lecturer' ? '/giang-day' : homePath(me) }];
  crumbs.push({ label: classroom.data ? `${classroom.data.course_code} · ${classroom.data.code}` : 'Lớp', to: SECTION[section] ? `/lop/${classId}` : undefined });
  if (SECTION[section]) crumbs.push({ label: SECTION[section] });
  return <nav aria-label="Vị trí" className="breadcrumb"><ol>{crumbs.map((c, i) => <li key={i}>{c.to && i < crumbs.length - 1 ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}</li>)}</ol></nav>;
}
