import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import type { ClassDetail } from '@/api/types';
import { Icon } from '@/components/icons';
import type { Material } from '@/features/materials';

/** Reading order of a class: lessons by position (published only for students), then class-wide materials. */
export function readingOrder(lessons: ClassDetail['lessons'], materials: Pick<Material, 'id' | 'title' | 'lesson_id' | 'active_version_id'>[], lecturer: boolean) {
  const shown = [...lessons].filter(l => lecturer || l.is_published).sort((a, b) => a.position - b.position);
  const readable = materials.filter(m => m.active_version_id);
  return [...shown.flatMap(lesson => readable.filter(m => m.lesson_id === lesson.id)), ...readable.filter(m => m.lesson_id === null)];
}

export function neighbours<T extends { id: string }>(order: T[], id: string): { previous: T | null; next: T | null } {
  const at = order.findIndex(m => m.id === id);
  if (at === -1) return { previous: null, next: null };
  return { previous: order[at - 1] ?? null, next: order[at + 1] ?? null };
}

export function ChapterNav({ classId, materialId }: { classId: string; materialId: string }) {
  const order = useQuery({ queryKey: ['reading-order', classId], queryFn: async ({ signal }) => {
    const [classroom, materials] = await Promise.all([apiFetch<ClassDetail>(`/classes/${classId}`, { signal }), apiFetch<Material[]>(`/classes/${classId}/materials`, { signal })]);
    return readingOrder(classroom.lessons, materials, classroom.role === 'lecturer');
  }, retry: false, staleTime: 60_000 });
  if (!order.data) return null;
  const { previous, next } = neighbours(order.data, materialId);
  if (!previous && !next) return null;
  return <nav className="chapter-nav" aria-label="Học liệu trước và tiếp theo">
    {previous ? <Link to={`/doc/${previous.active_version_id}?page=1`}><Icon name="arrowLeft" /><span><span className="metadata">Học liệu trước</span>{previous.title}</span></Link> : <span />}
    {next && <Link className="chapter-next" to={`/doc/${next.active_version_id}?page=1`}><span><span className="metadata">Tiếp theo</span>{next.title}</span><Icon name="arrowRight" /></Link>}
  </nav>;
}
