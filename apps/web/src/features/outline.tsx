import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { Icon } from '@/components/icons';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';

// GET /material-versions/{id}/outline: CONTRACT_V0 section 5 (RV58). Pages are 0-based.
export interface OutlineItem { level: number; title: string; page_index: number; page_end: number }

/** The material's own table of contents; empty when the file has none or it cannot be read. */
export function useOutline(versionId: string | null | undefined) {
  return useQuery({
    queryKey: ['outline', versionId], enabled: !!versionId, retry: false, staleTime: 5 * 60_000,
    queryFn: () => apiFetch<{ entries: OutlineItem[] }>(`/material-versions/${versionId}/outline`, { cache: 'no-store' }),
    select: data => Array.isArray(data?.entries) ? data.entries : [],
  });
}

/** Index of the most specific entry whose pages hold `page` (1-based), or -1. */
export function currentEntry(entries: OutlineItem[], page: number) {
  return entries.reduce((found, entry, i) => entry.page_index + 1 <= page && page <= entry.page_end + 1 ? i : found, -1);
}

/** "Mục lục" in the reader toolbar: jump to a heading's first page. */
export function OutlineMenu({ versionId, page, go }: { versionId: string; page: number; go: (page: number) => void }) {
  const outline = useOutline(versionId);
  const [open, setOpen] = useState(false);
  const here = useRef<HTMLDivElement>(null);
  // Open on the section being read, not on the first of many entries.
  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => { here.current?.focus(); here.current?.scrollIntoView?.({ block: 'center' }); });
    return () => cancelAnimationFrame(frame);
  }, [open]);
  const entries = outline.data ?? [];
  if (!entries.length) return null;
  const current = currentEntry(entries, page);
  return <DropdownMenu modal={false} open={open} onOpenChange={setOpen}>
    <DropdownMenuTrigger asChild><button type="button" className="reader-outline-trigger"><Icon name="list" /><span className="reader-outline-label">Mục lục</span></button></DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="reader-outline">
      {entries.map((entry, i) => <DropdownMenuItem key={i} ref={i === current ? here : undefined} aria-current={i === current ? 'true' : undefined} data-current={i === current ? '' : undefined} style={{ paddingInlineStart: `${12 + (entry.level - 1) * 16}px` }} onSelect={() => go(entry.page_index + 1)}>
        <span>{entry.title}</span><span className="reader-outline-page">tr. {entry.page_index + 1}</span>
      </DropdownMenuItem>)}
    </DropdownMenuContent>
  </DropdownMenu>;
}
