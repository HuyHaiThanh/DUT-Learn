import { useNavigate } from 'react-router-dom';
import { Icon } from '@/components/icons';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { TYPE_LABEL, targetPath, useMarkRead, useNotifications, type AppNotification } from '@/features/notifications/api';
import { relativeTime } from '@/lib/relativeTime';

function Row({ item, onOpen }: { item: AppNotification; onOpen: (item: AppNotification) => void }) {
  return <DropdownMenuItem className="notice-row" data-unread={!item.read_at && item.type !== 'due_soon'} onSelect={() => onOpen(item)}>
    <span className={`notice-dot notice-${item.type}`} aria-hidden="true" />
    <span className="notice-copy"><span className="notice-kind">{TYPE_LABEL[item.type]} · {item.class_code}</span><span className="notice-title">{item.title}</span>
      <span className="notice-time">{item.type === 'due_soon' ? `Hạn ${relativeTime(item.created_at)}` : relativeTime(item.created_at)}{!item.target && ' · Nội dung không còn khả dụng'}</span></span>
    {!item.read_at && item.type !== 'due_soon' && <span className="sr-only">Chưa đọc</span>}
  </DropdownMenuItem>;
}

export function NotificationBell({ userId }: { userId: string }) {
  const query = useNotifications(userId);
  const mark = useMarkRead(userId);
  const navigate = useNavigate();
  const data = query.data;
  const badge = (data?.unread_count ?? 0) + (data?.due_soon.length ?? 0);
  const today = new Date().toDateString();
  const items = data?.items ?? [];
  const fresh = items.filter(i => new Date(i.created_at).toDateString() === today);
  const older = items.filter(i => new Date(i.created_at).toDateString() !== today);
  function open(item: AppNotification) {
    if (!item.read_at && item.type !== 'due_soon') mark.mutate({ ids: [item.id] });
    if (item.target) navigate(targetPath(item.target));
  }
  return <DropdownMenu modal={false}>
    <DropdownMenuTrigger asChild><button type="button" className="shell-icon-button" aria-label={badge ? `Thông báo, ${badge} mục mới` : 'Thông báo'}><Icon name="bell" />{badge > 0 && <span className="shell-badge" aria-hidden="true">{badge > 99 ? '99+' : badge}</span>}</button></DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="notice-menu">
      <div className="notice-head"><p className="notice-heading">Thông báo</p>{(data?.unread_count ?? 0) > 0 && <button type="button" className="notice-all" onClick={() => mark.mutate({ all: true })}>Đánh dấu tất cả đã đọc</button>}</div>
      {query.isPending && <p className="notice-empty">Đang tải…</p>}
      {query.isError && <p className="notice-empty" role="alert">Không tải được thông báo.</p>}
      {data && !items.length && !data.due_soon.length && <p className="notice-empty">Chưa có thông báo nào. Học liệu mới, bài tập, điểm và thông báo lớp sẽ hiện ở đây.</p>}
      {!!data?.due_soon.length && <><p className="notice-group">Sắp đến hạn (24 giờ)</p>{data.due_soon.map(item => <Row key={item.id} item={item} onOpen={open} />)}</>}
      {!!fresh.length && <><p className="notice-group">Hôm nay</p>{fresh.map(item => <Row key={item.id} item={item} onOpen={open} />)}</>}
      {!!older.length && <><p className="notice-group">Trước đó</p>{older.map(item => <Row key={item.id} item={item} onOpen={open} />)}</>}
    </DropdownMenuContent>
  </DropdownMenu>;
}
