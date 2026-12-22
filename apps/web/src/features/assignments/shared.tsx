import { useId, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import type { Lesson } from '@/api/types';
import { LoginRedirect } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { isUnauthorized } from '@/features/auth';
import { formatDateTime } from '@/lib/datetime';
import { StatusPill } from '@/components/StatusPill';

export type FileInfo = { id: string; filename: string; size_bytes: number; content_type: string };
export type Assignment = { id: string; title: string; instructions: string; criteria: string; due_at: string | null; lesson_id: string | null; status: 'draft' | 'published' | 'closed'; submission_count: number; my_versions: number; my_grade_published: boolean; my_is_late?: boolean; my_last_submitted_at?: string | null; files?: FileInfo[] };
export type Grade = { revision_id: string; revision_no: number; status: 'draft' | 'published'; grade: number | null; comment: string; criteria_snapshot: string; published_at: string | null };
export type Version = { id: string; version_id: string; version_no: number; content: string; submitted_at: string; is_late: boolean; files?: FileInfo[]; grade: Pick<Grade, 'revision_id' | 'grade' | 'comment' | 'published_at'> | null };
export type Student = { student: { id: string; full_name: string; email: string }; versions: Pick<Version, 'id' | 'version_no' | 'submitted_at' | 'is_late'>[]; latest_grade: Grade | null };
export const labels = { draft: 'Nháp', published: 'Đang mở nộp', closed: 'Đã đóng' };
// Time left, rounded down so a close deadline never reads as further away than it is.
export function deadlineLabel(due: string, now = Date.now()): string {
  const remaining = new Date(due).getTime() - now;
  if (remaining < 0) return 'Đã quá hạn';
  if (remaining < 3600000) return 'Còn dưới 1 giờ';
  if (remaining < 86400000) return `Còn ${Math.floor(remaining / 3600000)} giờ`;
  const days = Math.floor(remaining / 86400000);
  const hours = Math.floor((remaining % 86400000) / 3600000);
  return hours ? `Còn ${days} ngày ${hours} giờ` : `Còn ${days} ngày`;
}
const URGENT_MS = 3 * 86400000;
/** Three days or less left (or already past): the only deadlines that get the warning colour. */
export function isUrgent(due: string | null, now = Date.now()): boolean {
  return !!due && new Date(due).getTime() - now <= URGENT_MS;
}
// What the deadline means for this student: a warning only while there is still something to hand in, and soon.
export function DeadlinePill({ item }: { item: Pick<Assignment, 'due_at' | 'status' | 'my_versions'> }) {
  if (!item.due_at || item.status === 'closed') return null;
  const overdue = new Date(item.due_at).getTime() < Date.now();
  if (item.my_versions) return <StatusPill tone="neutral" icon="clock">{overdue ? 'Đã hết hạn' : deadlineLabel(item.due_at)}</StatusPill>;
  return <StatusPill tone={overdue ? 'bad' : isUrgent(item.due_at) ? 'warn' : 'neutral'} icon="clock">{deadlineLabel(item.due_at)}</StatusPill>;
}
export function AssignmentStatus({ item }: { item: Assignment }) {
  return <StatusPill tone={item.status === 'published' ? 'ok' : 'neutral'} icon={item.status === 'closed' ? 'lock' : item.status === 'published' ? 'check' : 'clipboard'}>{labels[item.status]}</StatusPill>;
}
export const request = <T,>(path: string, body?: unknown, method = 'POST') => apiFetch<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
export function date(value: string | null) {
  if (!value) return 'không có';
  return formatDateTime(value);
}
export function localDate(value: string | null) {
  return value ? new Date(new Date(value).getTime() + 7 * 3600000).toISOString().slice(0, 16) : '';
}
export function ErrorMessage({ error, retry }: { error: Error | null; retry?: () => void }) {
  if (!error) return null;
  if (isUnauthorized(error)) return <LoginRedirect />;
  return <div><p role="alert" className="form-error">{error instanceof ApiError ? error.message : 'Không thể kết nối máy chủ. Vui lòng thử lại.'}</p>{retry && <Button variant="outline" onClick={retry}>Thử lại</Button>}</div>;
}
export function useRefresh() {
  const client = useQueryClient();
  const { classId } = useParams();
  return async () => { await client.invalidateQueries({ queryKey: ['assignments'] }); await client.invalidateQueries({ queryKey: ['progress', classId] }); };
}
export function Confirm({ label, description, action, disabled = false, primary = false }: { label: string; description: string; action: () => Promise<unknown>; disabled?: boolean; primary?: boolean }) {
  const [open, setOpen] = useState(false);
  const refresh = useRefresh();
  // A refused action (e.g. 409 after another tab changed the data) still refreshes what is shown.
  const mutation = useMutation({ mutationFn: action, onSuccess: async () => { await refresh(); setOpen(false); }, onError: () => { void refresh(); } });
  return <><Dialog title={label} description={description} trigger={<Button variant={primary ? 'default' : 'outline'} disabled={disabled}>{label}</Button>} open={open} onOpenChange={next => { setOpen(next); mutation.reset(); }} pending={mutation.isPending} focusCancel>
    <ErrorMessage error={mutation.error} /><Button disabled={mutation.isPending} onClick={() => mutation.mutate()}>{mutation.isPending ? 'Đang gửi…' : 'Xác nhận'}</Button>
  </Dialog>{mutation.isSuccess && <p role="status">Đã lưu thay đổi.</p>}</>;
}
export function AssignmentEditor({ classId, lessons, item }: { classId: string; lessons: Lesson[]; item?: Assignment }) {
  const [open, setOpen] = useState(false);
  const [dirty, setDirty] = useState(false);
  const id = useId();
  const refresh = useRefresh();
  const label = item ? 'Sửa' : 'Tạo bài tập';
  const mutation = useMutation({ mutationFn: (form: FormData) => request(item ? `/assignments/${item.id}` : `/classes/${classId}/assignments`, {
    title: form.get('title'), instructions: form.get('instructions'), criteria: form.get('criteria'),
    due_at: form.get('due_at') ? new Date(`${form.get('due_at')}+07:00`).toISOString() : null, lesson_id: form.get('lesson_id') || null,
  }, item ? 'PATCH' : 'POST'), onSuccess: async () => { await refresh(); setOpen(false); } });
  return <><Dialog title={label} description={item?.title ?? 'Bài tập'} open={open} onOpenChange={next => { if (!next && dirty && !window.confirm('Bỏ các thay đổi chưa lưu?')) return; setDirty(false); setOpen(next); mutation.reset(); }} pending={mutation.isPending} trigger={<Button>{label}</Button>}>
    <form onChange={e => { const form = e.currentTarget; setDirty(Array.from(form.elements).some(element => { if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) return element.value !== element.defaultValue; if (element instanceof HTMLSelectElement) return element.value !== (item?.lesson_id ?? ''); return false; })); }} aria-label={label} className="admin-form" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate(new FormData(e.currentTarget)); }}>
      <fieldset disabled={mutation.isPending} className="assignment-fields">
        <Label htmlFor={`${id}-title`}>Tiêu đề</Label><Input id={`${id}-title`} name="title" defaultValue={item?.title} required minLength={1} maxLength={200} />
        <Label htmlFor={`${id}-instructions`}>Hướng dẫn</Label><textarea id={`${id}-instructions`} name="instructions" defaultValue={item?.instructions} maxLength={20000} />
        <Label htmlFor={`${id}-criteria`}>Tiêu chí chấm</Label><textarea id={`${id}-criteria`} name="criteria" defaultValue={item?.criteria} maxLength={5000} />
        <Label htmlFor={`${id}-due`}>Hạn nộp</Label><Input id={`${id}-due`} name="due_at" type="datetime-local" defaultValue={localDate(item?.due_at ?? null)} />
        <Label htmlFor={`${id}-lesson`}>Bài học</Label><select id={`${id}-lesson`} name="lesson_id" defaultValue={item?.lesson_id ?? ''}><option value="">Không chọn bài học</option>{lessons.map(l => <option key={l.id} value={l.id}>{l.title}</option>)}</select>
      </fieldset><ErrorMessage error={mutation.error} /><Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang gửi…' : item ? 'Lưu thay đổi' : 'Tạo bài tập'}</Button>
    </form>
  </Dialog>{mutation.isSuccess && <p role="status">Đã lưu bài tập.</p>}</>;
}
