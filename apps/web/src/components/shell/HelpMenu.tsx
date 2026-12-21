import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useState } from 'react';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';

const SHORTCUTS: [string, string][] = [
  ['Ctrl + K hoặc /', 'Tìm nhanh lớp, học liệu, bài tập'],
  ['?', 'Mở bảng phím tắt này'],
  ['← / →', 'Trang trước / trang sau trong trình đọc'],
  ['Ctrl + Enter', 'Gửi câu hỏi cho trợ giảng'],
  ['Esc', 'Đóng hộp thoại, menu'],
];

export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}><DialogPrimitive.Portal><DialogPrimitive.Overlay className="admin-dialog-overlay" />
    <DialogPrimitive.Content className="admin-dialog"><DialogPrimitive.Title className="row-title">Phím tắt</DialogPrimitive.Title>
      <DialogPrimitive.Description className="metadata">Dùng được ở mọi trang khi không gõ trong ô nhập.</DialogPrimitive.Description>
      <dl className="shortcut-list">{SHORTCUTS.map(([keys, what]) => <div key={keys}><dt><kbd>{keys}</kbd></dt><dd>{what}</dd></div>)}</dl>
      <DialogPrimitive.Close asChild><Button variant="outline">Đóng</Button></DialogPrimitive.Close>
    </DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>;
}

export function HelpMenu({ onShortcuts, onTour }: { onShortcuts: () => void; onTour?: () => void }) {
  const [, setOpen] = useState(false);
  return <DropdownMenu modal={false} onOpenChange={setOpen}>
    <DropdownMenuTrigger asChild><button type="button" className="shell-icon-button" aria-label="Trợ giúp"><Icon name="help" /></button></DropdownMenuTrigger>
    <DropdownMenuContent align="end">
      <DropdownMenuItem onSelect={onShortcuts}>Phím tắt</DropdownMenuItem>
      {onTour && <DropdownMenuItem onSelect={onTour}>Xem hướng dẫn</DropdownMenuItem>}
      <p className="px-3 py-2 text-xs text-muted-foreground">DUTLearn · trợ giảng chỉ trả lời từ học liệu của lớp và luôn dẫn nguồn.</p>
    </DropdownMenuContent>
  </DropdownMenu>;
}

export function ThemeToggle({ theme, toggle }: { theme: 'light' | 'dark'; toggle: () => void }) {
  return <button type="button" className="shell-icon-button" aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'} aria-pressed={theme === 'dark'} onClick={toggle}><Icon name={theme === 'dark' ? 'sun' : 'moon'} /></button>;
}
