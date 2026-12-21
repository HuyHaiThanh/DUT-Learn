import type { ReactNode } from 'react';
import { Icon, type IconName } from '@/components/icons';

/** An empty list says what would be here and offers the one thing to do about it. */
export function EmptyState({ icon = 'info', title, children, action }: { icon?: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-state-icon"><Icon name={icon} /></span><div><p className="empty-state-title">{title}</p>{children && <p className="empty-state-text">{children}</p>}{action && <div className="empty-state-action">{action}</div>}</div></div>;
}
