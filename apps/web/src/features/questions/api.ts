import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';

export type QuestionStatus = 'open' | 'answered' | 'resolved';
export type Visibility = 'private' | 'class';
export interface QuestionSummary {
  id: string; class_id: string; title: string; status: QuestionStatus; visibility: Visibility; anonymous: boolean;
  pinned: boolean; hidden: boolean; author_name: string; mine: boolean; material_id: string | null; material_title: string | null;
  page_index: number | null; votes: number; voted: boolean; reply_count: number; created_at: string; answered_at: string | null;
}
export interface Reply { id: string; author_name: string; by_lecturer: boolean; mine: boolean; body: string; is_endorsed: boolean; created_at: string }
/** Unreadable sources come back with every field null and available=false. */
export interface SnapshotSource { version_id: string | null; material_title: string | null; page_index: number | null; page_label: string | null; available: boolean }
export interface QuestionDetail extends QuestionSummary {
  body: string; quote: string | null; version_id: string | null; source_available: boolean;
  tutor_snapshot: { content: string | null; sources: SnapshotSource[] } | null;
  replies: Reply[]; viewer: 'lecturer' | 'author' | 'student';
}
export interface QuestionInput {
  title: string; body: string; visibility: Visibility; anonymous: boolean;
  version_id?: string; page_index?: number; quote?: string; tutor_message_id?: string;
}
export type QuestionFilter = 'all' | 'mine' | 'open' | 'answered';

export const STATUS_LABEL: Record<QuestionStatus, string> = { open: 'Chưa trả lời', answered: 'Đã trả lời', resolved: 'Đã giải quyết' };

export function useQuestions(classId: string, filter: QuestionFilter, materialId = '') {
  const params = new URLSearchParams({ filter });
  if (materialId) params.set('material_id', materialId);
  return useQuery({
    queryKey: ['questions', classId, filter, materialId],
    queryFn: async ({ signal }) => { const data = await apiFetch<QuestionSummary[]>(`/classes/${classId}/questions?${params}`, { signal }); return Array.isArray(data) ? data : []; },
    retry: false,
  });
}

export function useQuestion(id: string | undefined) {
  return useQuery({ queryKey: ['question', id], queryFn: ({ signal }) => apiFetch<QuestionDetail>(`/questions/${id}`, { signal }), enabled: !!id, retry: false });
}

export function useQuestionMutations(id: string) {
  const client = useQueryClient();
  const done = (data?: QuestionDetail | void) => {
    if (data) client.setQueryData(['question', id], data);
    else void client.invalidateQueries({ queryKey: ['question', id] });
    void client.invalidateQueries({ queryKey: ['questions'] });
  };
  return {
    reply: useMutation({ mutationFn: (body: string) => apiFetch<QuestionDetail>(`/questions/${id}/replies`, { method: 'POST', body: JSON.stringify({ body }) }), onSuccess: done }),
    update: useMutation({ mutationFn: (patch: Partial<Pick<QuestionDetail, 'status' | 'pinned' | 'hidden' | 'title' | 'body'>>) => apiFetch<QuestionDetail>(`/questions/${id}`, { method: 'PATCH', body: JSON.stringify(patch) }), onSuccess: done }),
    vote: useMutation({ mutationFn: (on: boolean) => apiFetch<void>(`/questions/${id}/vote`, { method: on ? 'POST' : 'DELETE' }), onSuccess: () => done() }),
    endorse: useMutation({ mutationFn: (replyId: string) => apiFetch<QuestionDetail>(`/replies/${replyId}/endorse`, { method: 'POST' }), onSuccess: done }),
  };
}

export function createQuestion(classId: string, data: QuestionInput) {
  return apiFetch<QuestionDetail>(`/classes/${classId}/questions`, { method: 'POST', body: JSON.stringify(data) });
}

/** "Hỏi giảng viên" from the reader or the tutor: the reader's dialog listens for this. */
export const ASK_LECTURER_EVENT = 'dutlearn:ask-lecturer';
export interface AskLecturerDetail { title?: string; quote?: string; pageIndex?: number; tutorMessageId?: string }
export function askLecturer(detail: AskLecturerDetail) {
  window.dispatchEvent(new CustomEvent<AskLecturerDetail>(ASK_LECTURER_EVENT, { detail }));
}

/** A first title from a passage or a question: one line, at most 120 characters. */
export function draftTitle(text: string) {
  const line = text.trim().replace(/\s+/g, ' ');
  return line.length > 120 ? `${line.slice(0, 117).trimEnd()}…` : line;
}

export const questionPath = (classId: string, id: string) => `/lop/${classId}/hoi-dap/${id}`;
