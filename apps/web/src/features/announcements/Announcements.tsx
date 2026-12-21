import { useId, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ConfirmAction, CrudError } from '@/features/crud';
import { formatDateTime } from '@/lib/datetime';

export interface Announcement { id: string; class_id: string; title: string; body: string; pinned: boolean; created_at: string; updated_at: string; author_name: string }

export function useAnnouncements(classId: string) {
  return useQuery({ queryKey: ['announcements', classId], queryFn: () => apiFetch<Announcement[]>(`/classes/${classId}/announcements`), retry: false });
}

function Editor({ classId, item }: { classId: string; item?: Announcement }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [pinned, setPinned] = useState(false);
  const id = useId();
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => apiFetch<Announcement>(item ? `/announcements/${item.id}` : `/classes/${classId}/announcements`, { method: item ? 'PATCH' : 'POST', body: JSON.stringify({ title: title.trim(), body, pinned }) }),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['announcements', classId] }); setOpen(false); },
  });
  const label = item ? 'Sửa thông báo' : 'Đăng thông báo';
  return <Dialog title={label} description="Sinh viên của lớp nhận thông báo trong ứng dụng." open={open} pending={mutation.isPending}
    onOpenChange={next => { setOpen(next); if (next) { setTitle(item?.title ?? ''); setBody(item?.body ?? ''); setPinned(item?.pinned ?? false); mutation.reset(); } }}
    trigger={item ? <Button variant="outline" aria-label={`Sửa thông báo: ${item.title}`}>Sửa</Button> : <Button><Icon name="megaphone" />Đăng thông báo</Button>}>
    <form className="admin-form" aria-label={label} onSubmit={e => { e.preventDefault(); if (!mutation.isPending && title.trim()) mutation.mutate(); }}>
      <div className="form-field"><Label htmlFor={`${id}-title`}>Tiêu đề</Label><Input id={`${id}-title`} value={title} maxLength={200} required onChange={e => setTitle(e.target.value)} disabled={mutation.isPending} /></div>
      <div className="form-field"><Label htmlFor={`${id}-body`}>Nội dung</Label><textarea id={`${id}-body`} className="announcement-input" rows={5} maxLength={5000} value={body} onChange={e => setBody(e.target.value)} disabled={mutation.isPending} /><span className="metadata">{body.length}/5000 ký tự</span></div>
      <label className="check-row"><input type="checkbox" checked={pinned} onChange={e => setPinned(e.target.checked)} disabled={mutation.isPending} />Ghim lên đầu</label>
      <CrudError error={mutation.error} />
      <Button type="submit" disabled={mutation.isPending || !title.trim()}>{mutation.isPending ? 'Đang gửi…' : item ? 'Lưu' : 'Đăng'}</Button>
    </form>
  </Dialog>;
}

/** The class notice board: pinned first; lecturers post, edit and remove. */
export function Announcements({ classId, lecturer }: { classId: string; lecturer: boolean }) {
  const query = useAnnouncements(classId);
  const [all, setAll] = useState(false);
  const items = query.data ?? [];
  if (!lecturer && !items.length) return null;
  const shown = all ? items : items.slice(0, 3);
  return <section className="announcements" aria-labelledby={`ann-${classId}`}>
    <div className="admin-heading"><h2 id={`ann-${classId}`} className="section-title">Thông báo lớp</h2>{lecturer && <Editor classId={classId} />}</div>
    {query.isError && <p role="alert" className="form-error">Không tải được thông báo lớp.</p>}
    {lecturer && query.isSuccess && !items.length && <p className="metadata">Chưa có thông báo. Thông báo giúp nhắc lịch học, hạn nộp hoặc thay đổi của lớp.</p>}
    <ul className="announcement-list">{shown.map(item => <li key={item.id} className="announcement" data-pinned={item.pinned}>
      <div className="announcement-head"><span className="announcement-icon"><Icon name={item.pinned ? 'pin' : 'megaphone'} /></span><div className="announcement-copy"><h3 className="row-title">{item.title}{item.pinned && <span className="sr-only"> (đã ghim)</span>}</h3><p className="metadata">{item.author_name} · {formatDateTime(item.created_at)}</p></div>
        {lecturer && <div className="announcement-actions"><Editor classId={classId} item={item} /><ConfirmAction label="Xóa thông báo" short="Xóa" name={item.title} description={`Xóa thông báo “${item.title}”?`} action={() => apiFetch(`/announcements/${item.id}`, { method: 'DELETE' })} queryKeys={[['announcements', classId]]} /></div>}</div>
      {item.body && <p className="announcement-body">{item.body}</p>}
    </li>)}</ul>
    {items.length > 3 && <Button variant="outline" onClick={() => setAll(!all)}>{all ? 'Thu gọn' : `Xem tất cả (${items.length})`}</Button>}
  </section>;
}
