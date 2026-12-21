import { Navigate, useOutletContext, useParams } from 'react-router-dom';
import type { ClassOutletContext } from './ClassLayout';
import { Gradebook } from '@/features/lecturer/Gradebook';

export function GradebookPage() {
  const { classId = '' } = useParams();
  const { classroom } = useOutletContext<ClassOutletContext>();
  // Only lecturers have this tab; the server refuses anyone else (403/404).
  if (classroom.role !== 'lecturer') return <Navigate to={`/lop/${classId}`} replace />;
  return <Gradebook key={classId} classId={classId} />;
}
