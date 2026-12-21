import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';

export type SearchHit = { material_id: string; version_id: string; material_title: string; page_index: number; page_label: string | null; char_start: number; char_end: number; snippet: string; marks: [number, number][]; hl_start: number | null; hl_end: number | null };
export type Note = { id: string; class_id: string; material_id: string; version_id: string; material_title: string | null; page_index: number; char_start: number | null; char_end: number | null; quote: string | null; body: string | null; kind: 'note' | 'bookmark'; available: boolean; created_at: string; updated_at: string };
export type NoteInput = { version_id: string; page_index: number; kind?: 'note' | 'bookmark'; char_start?: number | null; char_end?: number | null; quote?: string | null; body?: string | null; source_message_id?: string };

export function searchClass(classId: string, q: string, materialId?: string, signal?: AbortSignal) {
  const params = new URLSearchParams({ q });
  if (materialId) params.set('material_id', materialId);
  return apiFetch<SearchHit[]>(`/classes/${classId}/search?${params}`, { signal });
}

/** Reader link for a hit: its page, with the first match highlighted when its offsets are known. */
export function hitPath(hit: Pick<SearchHit, 'version_id' | 'page_index' | 'hl_start' | 'hl_end'>) {
  const hl = hit.hl_start != null && hit.hl_end != null ? `&hl=${hit.hl_start}-${hit.hl_end}` : '';
  return `/doc/${hit.version_id}?page=${hit.page_index + 1}${hl}`;
}

export function notePath(note: Pick<Note, 'version_id' | 'page_index' | 'char_start' | 'char_end'>) {
  const hl = note.char_start != null && note.char_end != null ? `&hl=${note.char_start}-${note.char_end}` : '';
  return `/doc/${note.version_id}?page=${note.page_index + 1}${hl}`;
}

export const notesKey = (filter: { classId?: string; materialId?: string }) => ['notes', filter.classId ?? '', filter.materialId ?? ''];

export function useNotes(filter: { classId?: string; materialId?: string }, enabled = true) {
  const params = new URLSearchParams();
  if (filter.classId) params.set('class_id', filter.classId);
  if (filter.materialId) params.set('material_id', filter.materialId);
  return useQuery({ queryKey: notesKey(filter), queryFn: async ({ signal }) => { const data = await apiFetch<Note[]>(`/me/notes?${params}`, { signal }); return Array.isArray(data) ? data : []; }, retry: false, enabled });
}

export function useNoteMutations() {
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ['notes'] });
  return {
    create: useMutation({ mutationFn: (data: NoteInput) => apiFetch<Note>('/me/notes', { method: 'POST', body: JSON.stringify(data) }), onSuccess: done }),
    remove: useMutation({ mutationFn: (id: string) => apiFetch<void>(`/me/notes/${id}`, { method: 'DELETE' }), onSuccess: done }),
    update: useMutation({ mutationFn: ({ id, body }: { id: string; body: string }) => apiFetch<Note>(`/me/notes/${id}`, { method: 'PATCH', body: JSON.stringify({ body }) }), onSuccess: done }),
  };
}

/** "Sao chép kèm nguồn": the passage, then the material and page. */
export function citedCopy(text: string, title: string, pageLabel: string) {
  return `«${text.trim()}»\n— ${title}, tr. ${pageLabel}`;
}

/** Open the reader's find box with `q` (from "chưa đủ căn cứ"). */
export const FIND_EVENT = 'dutlearn:find';
export function findInMaterial(q: string) {
  window.dispatchEvent(new CustomEvent(FIND_EVENT, { detail: q.trim().slice(0, 200) }));
}

/** Ask the tutor panel to prefill its question box (it listens for this event). */
export const ASK_EVENT = 'dutlearn:ask';
export function askTutor(text: string) {
  const passage = text.trim().replace(/\s+/g, ' ').slice(0, 600);
  window.dispatchEvent(new CustomEvent(ASK_EVENT, { detail: `Giải thích đoạn: «${passage}»` }));
}

/** Offsets (code points) of the selection inside `root`'s text, or null when it falls outside. */
export function selectionOffsets(root: Element, selection: Selection | null): [number, number] | null {
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null;
  const before = document.createRange();
  before.selectNodeContents(root);
  before.setEnd(range.startContainer, range.startOffset);
  const start = Array.from(before.toString()).length;
  const length = Array.from(range.toString()).length;
  return length ? [start, start + length] : null;
}
