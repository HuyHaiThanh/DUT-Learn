import { apiFetch } from '@/api/client';
import type { ClassSummary } from '@/api/types';

export interface Citation {
  id: string; ordinal: number; material_id: string; material_title: string;
  version_id: string; page_index: number; page_label: string | null; excerpt: string;
  /** Display number by first appearance in the answer (web only); `ordinal` is the stored one. */
  label?: number;
}
export interface Message {
  id: string; role: string; content: string | null; status: string;
  mode?: 'answer' | 'hint'; model?: string | null; citations: Citation[]; notice?: string | null; limitation?: string | null;
  /** UX4: my rating of an assistant answer. */
  my_rating?: 'helpful' | 'wrong' | null;
  /** RV91, this visit only: asked about the open page; the question as the tutor read it. */
  focus?: 'page'; understood_as?: string | null;
}
export interface Answer {
  session_id: string; message_id: string; status: string; answer: string;
  model: string; citations: Citation[]; limitation: string | null; understood_as?: string | null;
}
export interface Context { class_id: string; material_id: string; class_code?: string; course_name?: string; material_title?: string }
export interface Position extends Context {
  version_id: string; page_index: number; page_label: string; material_title: string;
  course_name: string; updated_at: string;
}

/** Page text has no material metadata; resolve it through the existing authorized lists. */
export async function readerContext(versionId: string, signal: AbortSignal): Promise<(Context & { material_title: string }) | null> {
  const classes = await apiFetch<ClassSummary[]>('/classes', { signal, cache: 'no-store' });
  // One class failing (just closed → 404, or a 5xx) must not hide the class that owns this version.
  const lists = await Promise.allSettled(classes.map(async classroom => {
    const materials = await apiFetch<{ id: string; title: string; active_version_id: string | null; versions?: { id: string }[] }[]>(`/classes/${classroom.id}/materials`, { signal, cache: 'no-store' });
    const material = materials.find(m => m.active_version_id === versionId || m.versions?.some(v => v.id === versionId));
    return material ? { class_id: classroom.id, material_id: material.id, material_title: material.title, class_code: classroom.code, course_name: classroom.course_name } : null;
  }));
  if (signal.aborted) throw signal.reason;
  for (const list of lists) if (list.status === 'fulfilled' && list.value) return list.value;
  // Not found anywhere readable: surface a failure (so the reader can say so and retry) instead of "no context".
  const failed = lists.find(list => list.status === 'rejected');
  if (failed) throw failed.reason;
  return null;
}
