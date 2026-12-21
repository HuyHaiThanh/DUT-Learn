import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useQueries, useQuery } from '@tanstack/react-query';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { hitPath } from '@/features/reader/api';
import { useSearch } from '@/features/reader/ReaderTools';
import { apiFetch } from '@/api/client';
import type { ClassSummary, Me } from '@/api/types';
import { Icon, type IconName } from '@/components/icons';
import { homePath } from '@/features/auth';
import { formatLabel, type Material } from '@/features/materials';
import { useTheme } from '@/lib/theme';

export interface PaletteItem { id: string; label: string; hint: string; icon: IconName; run: () => void; keywords?: string }

/** Lower case without Vietnamese marks, so "de quy" finds "Đệ quy". */
export function fold(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
}

export function filterItems(items: PaletteItem[], query: string): PaletteItem[] {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return items;
  return items.filter(item => { const text = fold(`${item.label} ${item.hint} ${item.keywords ?? ''}`); return words.every(word => text.includes(word)); });
}

type AssignmentRow = { id: string; title: string; status: string };

/** Ctrl+K / "/": jump to a class, material, assignment or page by name. */
export function CommandPalette({ me, open, onOpenChange, extra }: { me: Me; open: boolean; onOpenChange: (open: boolean) => void; extra?: (query: string, close: () => void) => PaletteItem[] }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const [theme, toggleTheme] = useTheme();
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const classes = useQuery({ queryKey: ['palette', 'classes', me.id], queryFn: () => apiFetch<ClassSummary[]>('/classes'), enabled: open, staleTime: 60_000, retry: false });
  const perClass = useQueries({ queries: (classes.data ?? []).flatMap(c => [
    { queryKey: ['palette', 'materials', c.id, c.role], queryFn: () => apiFetch<Material[]>(`/classes/${c.id}/materials`), enabled: open, staleTime: 60_000, retry: false },
    { queryKey: ['palette', 'assignments', c.id, c.role], queryFn: () => apiFetch<AssignmentRow[]>(`/classes/${c.id}/assignments`), enabled: open, staleTime: 60_000, retry: false },
  ]) });
  const close = () => onOpenChange(false);
  const go = (to: string) => () => { close(); navigate(to); };
  const items = useMemo(() => {
    const list: PaletteItem[] = [{ id: 'home', label: 'Trang chủ', hint: 'Đi tới', icon: 'home', run: go(homePath(me)) }];
    for (const [index, c] of (classes.data ?? []).entries()) {
      list.push({ id: `class:${c.id}`, label: `${c.course_name} · ${c.code}`, hint: 'Lớp', icon: 'users', run: go(`/lop/${c.id}`), keywords: c.course_code });
      list.push({ id: `tasks:${c.id}`, label: `Bài tập · ${c.code}`, hint: 'Trang', icon: 'clipboard', run: go(`/lop/${c.id}/bai-tap`) });
      list.push({ id: `practice:${c.id}`, label: `Luyện tập · ${c.code}`, hint: 'Trang', icon: 'check', run: go(`/lop/${c.id}/luyen-tap`) });
      list.push({ id: `progress:${c.id}`, label: `Tiến độ · ${c.code}`, hint: 'Trang', icon: 'list', run: go(`/lop/${c.id}/tien-do`) });
      for (const m of (perClass[index * 2]?.data as Material[] | undefined) ?? []) if (m.active_version_id) list.push({ id: `material:${m.id}`, label: m.title, hint: `${formatLabel(m)} · ${c.code}`, icon: m.source_format === 'code' ? 'code' : m.source_format === 'slides' ? 'slides' : 'book', run: go(`/doc/${m.active_version_id}?page=1`) });
      for (const a of (perClass[index * 2 + 1]?.data as AssignmentRow[] | undefined) ?? []) if (c.role === 'lecturer' || a.status !== 'draft') list.push({ id: `assignment:${a.id}`, label: a.title, hint: `Bài tập · ${c.code}`, icon: 'clipboard', run: go(`/lop/${c.id}/bai-tap/${a.id}`) });
    }
    if (me.system_role === 'admin') list.push({ id: 'admin', label: 'Quản trị', hint: 'Đi tới', icon: 'shield', run: go('/quan-tri') });
    list.push({ id: 'theme', label: theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối', hint: 'Lệnh', icon: theme === 'dark' ? 'sun' : 'moon', run: () => { toggleTheme(); close(); } });
    return list;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classes.data, perClass.map(q => q.dataUpdatedAt).join(), theme, me]);
  // UX3: inside a class, also search the text of its materials (debounced, server-side).
  const location = useLocation();
  const classId = /^\/lop\/([^/]+)/.exec(location.pathname)?.[1];
  const [term, setTerm] = useState('');
  useEffect(() => { const timer = window.setTimeout(() => setTerm(query.trim()), 300); return () => window.clearTimeout(timer); }, [query]);
  const content = useSearch(open ? classId : undefined, term);
  const contentItems: PaletteItem[] = term && term === query.trim() ? (content.data ?? []).slice(0, 8).map(hit => ({ id: `hit:${hit.version_id}:${hit.page_index}:${hit.char_start}`, label: hit.snippet, hint: `Trong học liệu · ${hit.material_title} · tr. ${hit.page_label ?? hit.page_index + 1}`, icon: 'search' as const, run: () => { close(); navigate(hitPath(hit)); } })) : [];
  const shown = [...(extra?.(query, close) ?? []), ...filterItems(items, query), ...contentItems].slice(0, 48);
  useEffect(() => { setActive(0); }, [query]);
  useEffect(() => { if (!open) setQuery(''); }, [open]);
  const loading = classes.isPending || perClass.some(q => q.isPending);
  return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
    <DialogPrimitive.Portal><DialogPrimitive.Overlay className="admin-dialog-overlay" />
      <DialogPrimitive.Content className="palette" aria-describedby={undefined} onOpenAutoFocus={e => { e.preventDefault(); input.current?.focus(); }}>
        <DialogPrimitive.Title className="sr-only">Tìm nhanh</DialogPrimitive.Title>
        <div className="palette-input"><Icon name="search" /><input ref={input} role="combobox" aria-expanded="true" aria-controls={listId} aria-activedescendant={shown[active] ? `${listId}-${active}` : undefined} aria-label="Tìm lớp, học liệu, bài tập" placeholder="Tìm lớp, học liệu, bài tập…" value={query} onChange={e => setQuery(e.target.value)}
          onKeyDown={e => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setActive(i => Math.min(i + 1, shown.length - 1)); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(i => Math.max(i - 1, 0)); }
            else if (e.key === 'Enter' && shown[active]) { e.preventDefault(); shown[active].run(); }
          }} /><kbd>Esc</kbd></div>
        <ul id={listId} role="listbox" aria-label="Kết quả" className="palette-list">
          {shown.map((item, i) => <li key={item.id} id={`${listId}-${i}`} role="option" aria-selected={i === active} className="palette-item" onMouseMove={() => setActive(i)} onClick={() => item.run()}><Icon name={item.icon} /><span className="palette-label">{item.label}</span><span className="palette-hint">{item.hint}</span></li>)}
          {!shown.length && <li className="palette-empty" role="presentation">{loading ? 'Đang tải danh sách…' : 'Không thấy kết quả. Thử từ khóa khác.'}</li>}
        </ul>
        <p className="palette-foot"><kbd>↑</kbd><kbd>↓</kbd> chọn · <kbd>Enter</kbd> mở · <kbd>Ctrl</kbd>+<kbd>K</kbd> mở lại</p>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
