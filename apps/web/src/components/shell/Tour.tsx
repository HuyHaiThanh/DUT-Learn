import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useEffect, useLayoutEffect, useState } from 'react';
import type { Me } from '@/api/types';
import { Button } from '@/components/ui/button';

/** UX9: a short first-run tour per role, anchored to elements marked `data-tour`. */
export type TourRole = 'student' | 'lecturer' | 'admin';
interface Step { target?: string; title: string; body: string }

export const STEPS: Record<TourRole, Step[]> = {
  student: [
    { target: 'tasks', title: 'Việc hôm nay', body: 'Bài tập sắp đến hạn và học liệu mới của các lớp hiện ở đây. Bấm vào một dòng để đi thẳng tới việc đó.' },
    { target: 'classes', title: 'Lớp đang học', body: 'Mỗi lớp có chương, học liệu, bài tập, luyện tập và hỏi đáp. Chấm xanh cho biết học liệu bạn chưa mở.' },
    { title: 'Trình đọc và trợ giảng', body: 'Trong trình đọc, bôi đen một đoạn để hỏi trợ giảng hoặc hỏi giảng viên. Mỗi câu trả lời có nguồn [n]; bấm vào để mở đúng trang trong học liệu.' },
    { target: 'bell', title: 'Hỏi đáp và thông báo', body: 'Khi giảng viên trả lời câu hỏi, công bố điểm hay học liệu mới, chuông này báo cho bạn. Tab “Hỏi đáp” của lớp chứa các câu đã hỏi.' },
  ],
  lecturer: [
    { target: 'classes', title: 'Việc cần xử lý', body: 'Mỗi lớp cho biết số việc đang chờ: bài nộp chưa chấm, câu hỏi chưa trả lời, câu AI chờ duyệt, báo lỗi câu luyện tập.' },
    { title: 'Tải học liệu', body: 'Ở trang Bài học của lớp, chọn nhiều tệp một lần (PDF, PowerPoint, Word, mã nguồn). Học liệu chỉ đến sinh viên và trợ giảng sau khi bạn công bố.' },
    { title: 'AI đề xuất câu luyện tập', body: 'Ở tab Luyện tập, chọn học liệu và khoảng trang; AI soạn câu nháp kèm nguồn. Bạn duyệt từng câu trước khi công bố.' },
    { title: 'Bảng điểm', body: 'Tab Bảng điểm hiện điểm đã công bố và trạng thái nộp của từng sinh viên; xuất CSV để mở bằng Excel.' },
  ],
  admin: [
    { target: 'admin-users', title: 'Người dùng', body: 'Tạo tài khoản, khóa hoặc đặt lại mật khẩu. Quản trị viên không đọc được nội dung học tập của lớp.' },
    { target: 'admin-classes', title: 'Lớp học phần', body: 'Tạo lớp theo học phần và học kỳ, mở hoặc đóng lớp.' },
    { title: 'Nhập danh sách CSV', body: 'Trong trang thành viên của một lớp, nhập danh sách từ CSV: xem trước từng dòng, rồi xác nhận. Mật khẩu tạm của tài khoản mới chỉ tải về được một lần.' },
  ],
};

export const tourKey = (userId: string) => `dutlearn:tour:${userId}`;
/** Unit tests render many pages; they turn the automatic tour on only where they test it. */
export const autoTour = { enabled: import.meta.env.MODE !== 'test' };
// `dutlearn:tour:off` (set by the E2E suite) disables the automatic tour for every account.
export function tourSeen(userId: string) { try { return localStorage.getItem('dutlearn:tour:off') !== null || localStorage.getItem(tourKey(userId)) !== null; } catch { return true; } }
export function markTourSeen(userId: string) { try { localStorage.setItem(tourKey(userId), new Date().toISOString()); } catch { /* storage off */ } }

export function tourRole(me: Me, pathname: string): TourRole {
  if (pathname.startsWith('/quan-tri') || (me.system_role === 'admin' && !me.classes.length)) return 'admin';
  if (pathname.startsWith('/giang-day') || (me.classes.some(c => c.role === 'lecturer') && !me.classes.some(c => c.role === 'student'))) return 'lecturer';
  return 'student';
}

function place(target: string | undefined): { top: number; left: number } | null {
  const element = target ? document.querySelector<HTMLElement>(`[data-tour="${target}"]`) : null;
  // A hidden anchor (narrow layout, collapsed menu) falls back to a centred card.
  if (!element || element.checkVisibility?.() === false) return null;
  // Phones: the target scrolls to the top and the card docks at the bottom, so neither covers the other.
  if (window.innerWidth < 600) { element.scrollIntoView?.({ block: 'start' }); return { top: -1, left: -1 }; }
  element.scrollIntoView?.({ block: 'nearest' });
  const rect = element.getBoundingClientRect();
  const width = Math.min(360, window.innerWidth - 24);
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12));
  const below = rect.bottom + 12;
  const top = below + 240 > window.innerHeight ? Math.max(12, rect.top - 268) : below;
  return { top, left };
}

export function Tour({ role, open, onClose }: { role: TourRole; open: boolean; onClose: () => void }) {
  const steps = STEPS[role];
  const [index, setIndex] = useState(0);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const step = steps[Math.min(index, steps.length - 1)];
  useEffect(() => { if (open) setIndex(0); }, [open]);
  useLayoutEffect(() => {
    if (!open) return;
    const element = step.target ? document.querySelector(`[data-tour="${step.target}"]`) : null;
    element?.classList.add('tour-target');
    const update = () => setPosition(old => { const next = place(step.target); return old?.top === next?.top && old?.left === next?.left ? old : next; });
    update();
    // Content above the block may still be loading and push it down without resizing it.
    const timer = window.setInterval(update, 200);
    return () => { window.clearInterval(timer); element?.classList.remove('tour-target'); };
  }, [open, step]);
  const last = index >= steps.length - 1;
  return <DialogPrimitive.Root open={open} onOpenChange={next => { if (!next) onClose(); }}>
    <DialogPrimitive.Portal><DialogPrimitive.Overlay className="tour-overlay" />
      <DialogPrimitive.Content className={`admin-dialog tour-card${position ? ' is-anchored' : ''}${position?.top === -1 ? ' is-docked' : ''}`} style={position && position.top !== -1 ? { top: position.top, left: position.left } : undefined} aria-describedby="tour-body">
        <p className="metadata" aria-live="polite">Bước {index + 1}/{steps.length}</p>
        <DialogPrimitive.Title className="row-title">{step.title}</DialogPrimitive.Title>
        <DialogPrimitive.Description id="tour-body">{step.body}</DialogPrimitive.Description>
        <div className="practice-actions">
          {index > 0 && <Button variant="outline" onClick={() => setIndex(index - 1)}>Trước</Button>}
          <Button onClick={() => last ? onClose() : setIndex(index + 1)}>{last ? 'Xong' : 'Tiếp'}</Button>
          <DialogPrimitive.Close asChild><Button variant="ghost">Bỏ qua</Button></DialogPrimitive.Close>
        </div>
      </DialogPrimitive.Content></DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
