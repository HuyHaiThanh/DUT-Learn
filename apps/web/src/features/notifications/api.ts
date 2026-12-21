import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';

export type NotificationType = 'material_published' | 'assignment_published' | 'grade_published' | 'announcement' | 'question_new' | 'question_answered' | 'practice_reported' | 'submission_comment' | 'due_soon';
export interface Target { kind: 'material' | 'assignment' | 'class' | 'question' | 'practice'; class_id: string; id: string; version_id: string | null }
export interface AppNotification { id: string; type: NotificationType; class_id: string; class_code: string; title: string; created_at: string; read_at: string | null; target: Target | null }
export interface NotificationList { items: AppNotification[]; due_soon: AppNotification[]; unread_count: number }

export function targetPath(target: Target): string {
  switch (target.kind) {
    case 'material': return `/doc/${target.version_id}?page=1`;
    case 'assignment': return `/lop/${target.class_id}/bai-tap/${target.id}`;
    case 'question': return `/lop/${target.class_id}/hoi-dap/${target.id}`;
    case 'practice': return `/lop/${target.class_id}/luyen-tap`;
    default: return `/lop/${target.class_id}`;
  }
}

export const TYPE_LABEL: Record<NotificationType, string> = {
  material_published: 'Học liệu', assignment_published: 'Bài tập', grade_published: 'Điểm', announcement: 'Thông báo lớp',
  question_new: 'Câu hỏi mới', question_answered: 'Giảng viên đã trả lời', practice_reported: 'Báo lỗi câu hỏi', submission_comment: 'Bình luận bài nộp', due_soon: 'Sắp đến hạn',
};

export function useNotifications(userId: string) {
  return useQuery({ queryKey: ['notifications', userId], queryFn: async () => { const body = await apiFetch<Partial<NotificationList> | null>('/me/notifications'); return { items: body?.items ?? [], due_soon: body?.due_soon ?? [], unread_count: body?.unread_count ?? 0 } satisfies NotificationList; }, refetchInterval: 60_000, refetchOnWindowFocus: true, retry: false });
}

export function useMarkRead(userId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { ids?: string[]; all?: boolean }) => apiFetch('/me/notifications/read', { method: 'POST', body: JSON.stringify(body) }),
    onSettled: () => client.invalidateQueries({ queryKey: ['notifications', userId] }),
  });
}
