import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { askTutor, citedCopy, hitPath, notePath, searchClass, selectionOffsets, useNoteMutations, useNotes, type Note, type SearchHit } from './api';

/** Snippet with matched spans marked (offsets come from the server, no HTML). */
export function Snippet({ text, marks }: { text: string; marks: [number, number][] }) {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const [start, end] of marks) {
    if (start < at || end > text.length) continue;
    parts.push(text.slice(at, start), <mark key={start}>{text.slice(start, end)}</mark>);
    at = end;
  }
  parts.push(text.slice(at));
  return <>{parts}</>;
}

export function useSearch(classId: string | undefined, q: string, materialId?: string) {
  const term = q.trim();
  return useQuery({ queryKey: ['search', classId, materialId ?? '', term], queryFn: ({ signal }) => searchClass(classId!, term, materialId, signal), enabled: !!classId && term.length >= 2, retry: false, staleTime: 30_000 });
}

export function SearchResults({ hits, current, onPick }: { hits: SearchHit[]; current?: number; onPick: (hit: SearchHit) => void }) {
  return <ol className="search-results">{hits.map((hit, index) => <li key={`${hit.version_id}-${hit.page_index}-${hit.char_start}`}>
    <button type="button" aria-current={index === current ? 'true' : undefined} onClick={() => onPick(hit)}><span className="metadata">{hit.material_title} · trang {hit.page_label ?? hit.page_index + 1}</span><span className="search-snippet"><Snippet text={hit.snippet} marks={hit.marks} /></span></button>
  </li>)}</ol>;
}

/** Find in this material (toolbar button, Ctrl+F while the reader has focus). */
export function DocSearch({ classId, materialId }: { classId?: string; materialId?: string }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [index, setIndex] = useState(0);
  const id = useId();
  const navigate = useNavigate();
  const search = useSearch(classId, submitted, materialId);
  const hits = search.data ?? [];
  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'f' && document.activeElement?.closest('.reader-page')) { e.preventDefault(); setOpen(true); }
    }
    function find(e: Event) { const text = (e as CustomEvent<string>).detail; if (typeof text !== 'string' || text.length < 2) return; setQ(text); setSubmitted(text); setIndex(0); setOpen(true); }
    window.addEventListener('keydown', keydown);
    window.addEventListener('dutlearn:find', find);
    return () => { window.removeEventListener('keydown', keydown); window.removeEventListener('dutlearn:find', find); };
  }, []);
  function go(hit: SearchHit, at: number) { setIndex(at); setOpen(false); navigate(hitPath(hit)); }
  const step = (by: number) => { if (hits.length) go(hits[(index + by + hits.length) % hits.length], (index + by + hits.length) % hits.length); };
  return <>{!open && submitted && hits.length > 0 && <div className="search-bar" role="group" aria-label="Kết quả tìm kiếm">
    <span className="metadata">“{submitted}” · {index + 1}/{hits.length}</span>
    <button type="button" aria-label="Kết quả trước" onClick={() => step(-1)}>‹</button><button type="button" aria-label="Kết quả kế tiếp" onClick={() => step(1)}>›</button>
    <button type="button" aria-label="Đóng tìm kiếm" onClick={() => { setSubmitted(''); setQ(''); }}><Icon name="close" /></button>
  </div>}<Dialog title="Tìm trong học liệu" description="Tìm theo từ khóa trong học liệu đang đọc. Enter: kết quả kế tiếp, Shift+Enter: kết quả trước." open={open} pending={false} onOpenChange={setOpen}
    trigger={<button type="button" className="reader-tool" aria-label="Tìm trong học liệu (Ctrl+F)" disabled={!classId}><Icon name="search" /></button>}>
    <form className="admin-form" role="search" onSubmit={e => {
      e.preventDefault();
      const term = q.trim();
      if (term !== submitted) { setSubmitted(term); setIndex(0); return; }
      if (!hits.length) return;
      const shift = (e.nativeEvent as SubmitEvent & { shiftKey?: boolean }).shiftKey;
      const next = (index + (shift ? hits.length - 1 : 1)) % hits.length;
      go(hits[next], next);
    }}>
      <div className="form-field"><Label htmlFor={id}>Từ khóa</Label><Input id={id} value={q} onChange={e => setQ(e.target.value)} minLength={2} maxLength={200} autoFocus onKeyDown={e => {
        if (e.key === 'Enter' && hits.length && q.trim() === submitted) { e.preventDefault(); const next = (index + (e.shiftKey ? hits.length - 1 : 1)) % hits.length; go(hits[next], next); }
      }} /></div>
      <Button type="submit" disabled={q.trim().length < 2}>Tìm</Button>
    </form>
    {search.isFetching && <p role="status" className="metadata">Đang tìm…</p>}
    {search.isError && <p role="alert" className="form-error">{search.error instanceof ApiError ? search.error.message : 'Không tìm được. Vui lòng thử lại.'}</p>}
    {search.isSuccess && (hits.length ? <><p role="status" className="metadata">{hits.length} kết quả</p><SearchResults hits={hits} current={index} onPick={hit => go(hit, hits.indexOf(hit))} /></> : <p role="status" className="metadata">Không có kết quả cho “{submitted}”.</p>)}
  </Dialog></>;
}

export function BookmarkButton({ materialId, versionId, pageIndex }: { materialId?: string; versionId: string; pageIndex: number }) {
  const notes = useNotes({ materialId }, !!materialId);
  const { create, remove } = useNoteMutations();
  const mark = notes.data?.find(n => n.kind === 'bookmark' && n.version_id === versionId && n.page_index === pageIndex);
  const busy = create.isPending || remove.isPending;
  return <button type="button" className="reader-tool" aria-pressed={!!mark} aria-label={mark ? 'Bỏ đánh dấu trang' : 'Đánh dấu trang'} disabled={!materialId || busy || notes.isPending}
    onClick={() => { if (mark) remove.mutate(mark.id); else create.mutate({ version_id: versionId, page_index: pageIndex, kind: 'bookmark' }); }}><Icon name="bookmark" /></button>;
}

function NoteText({ note }: { note: Note }) {
  return <>{note.quote && <blockquote className="note-quote">{note.quote}</blockquote>}{note.body && <p className="note-body">{note.body}</p>}{!note.available && <p className="metadata"><Icon name="alert" />Nguồn không còn khả dụng</p>}</>;
}

export function NoteList({ notes, showTitle = false }: { notes: Note[]; showTitle?: boolean }) {
  const { remove } = useNoteMutations();
  if (!notes.length) return <p className="state-panel">Chưa có ghi chú. Bôi đen một đoạn và chọn “Ghi chú”, hoặc đánh dấu trang trên thanh công cụ.</p>;
  return <ul className="note-list">{notes.map(note => <li key={note.id} className="note-item">
    <div className="note-head">{note.available ? <Link to={notePath(note)}>{showTitle && note.material_title ? `${note.material_title} · ` : ''}{note.kind === 'bookmark' ? 'Đánh dấu' : 'Trang'} {note.page_index + 1}</Link> : <span>{note.kind === 'bookmark' ? 'Đánh dấu' : 'Trang'} {note.page_index + 1}</span>}
      <button type="button" className="note-delete" aria-label={`Xóa ghi chú trang ${note.page_index + 1}`} disabled={remove.isPending} onClick={() => remove.mutate(note.id)}><Icon name="trash" /></button></div>
    <NoteText note={note} />
  </li>)}</ul>;
}

export function NotesPanel({ materialId }: { materialId: string }) {
  const notes = useNotes({ materialId });
  if (notes.isPending) return <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải ghi chú…</p>;
  if (notes.isError) return <p role="alert" className="state-panel">Không tải được ghi chú. <Button variant="outline" onClick={() => void notes.refetch()}>Thử lại</Button></p>;
  return <div className="notes-panel"><NoteList notes={notes.data} /></div>;
}

/** Right pane: tutor and notes, as two tabs. */
export function SidePanel({ tutor, notes }: { tutor: ReactNode; notes: ReactNode }) {
  const [tab, setTab] = useState<'tutor' | 'notes'>('tutor');
  useEffect(() => {
    const show = () => setTab('tutor');
    window.addEventListener('dutlearn:ask', show);
    return () => window.removeEventListener('dutlearn:ask', show);
  }, []);
  return <div className="side-panel">
    <div className="side-tabs" role="tablist" aria-label="Khung bên">
      {(['tutor', 'notes'] as const).map(key => <button key={key} id={`side-tab-${key}`} role="tab" type="button" aria-selected={tab === key} aria-controls={`side-pane-${key}`} tabIndex={tab === key ? 0 : -1} onClick={() => setTab(key)}
        onKeyDown={e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); const next = key === 'tutor' ? 'notes' : 'tutor'; setTab(next); document.getElementById(`side-tab-${next}`)?.focus(); } }}>{key === 'tutor' ? 'Hỏi đáp' : 'Ghi chú'}</button>)}
    </div>
    <div id="side-pane-tutor" role="tabpanel" aria-labelledby="side-tab-tutor" hidden={tab !== 'tutor'} className="side-pane">{tutor}</div>
    <div id="side-pane-notes" role="tabpanel" aria-labelledby="side-tab-notes" hidden={tab !== 'notes'} className="side-pane">{tab === 'notes' && notes}</div>
  </div>;
}

type Picked = { text: string; offsets: [number, number] | null; top: number; left: number };

/** Floating menu for a text selection inside `root`: ask, note, copy with source. */
export function SelectionMenu({ root, offsetsRoot, versionId, pageIndex, pageLabel, title, onAsk, onAskLecturer }: { root: RefObject<HTMLElement | null>; offsetsRoot?: RefObject<HTMLElement | null>; versionId: string; pageIndex: number; pageLabel: string; title: string; onAsk: () => void; onAskLecturer?: (text: string) => void }) {
  const [picked, setPicked] = useState<Picked | null>(null);
  const [noting, setNoting] = useState<Picked | null>(null);
  const [body, setBody] = useState('');
  const [copied, setCopied] = useState(false);
  const { create } = useNoteMutations();
  const id = useId();
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function read() {
      const selection = window.getSelection();
      const container = root.current;
      const text = selection?.toString().trim() ?? '';
      if (!container || !selection || selection.rangeCount === 0 || !text || !container.contains(selection.anchorNode)) { setPicked(null); return; }
      const range = selection.getRangeAt(0);
      const rect = typeof range.getBoundingClientRect === 'function' ? range.getBoundingClientRect() : { top: 0, left: 0, width: 0 };
      const inner = offsetsRoot?.current;
      setPicked({ text: text.slice(0, 1000), offsets: inner ? selectionOffsets(inner, selection) : null, top: rect.top, left: rect.left + rect.width / 2 });
      setCopied(false);
    }
    function up(e: Event) { if (menu.current?.contains(e.target as Node)) return; window.setTimeout(read, 0); }
    function key(e: KeyboardEvent) {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'a') { e.preventDefault(); read(); requestAnimationFrame(() => menu.current?.querySelector('button')?.focus()); }
      else if (e.key === 'Escape') setPicked(null);
    }
    document.addEventListener('mouseup', up);
    document.addEventListener('touchend', up);
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('mouseup', up); document.removeEventListener('touchend', up); document.removeEventListener('keydown', key); };
  }, [root, offsetsRoot]);
  useEffect(() => { setPicked(null); }, [versionId, pageIndex]);
  return <>
    {picked && <div ref={menu} className="selection-menu" role="toolbar" aria-label="Thao tác với đoạn đã chọn" style={{ top: Math.max(8, picked.top - 48), left: picked.left }}>
      <button type="button" onClick={() => { askTutor(picked.text); onAsk(); setPicked(null); }}><Icon name="spark" />Hỏi trợ giảng</button>
      {onAskLecturer && <button type="button" onClick={() => { onAskLecturer(picked.text); setPicked(null); }}><Icon name="help" />Hỏi giảng viên</button>}
      <button type="button" onClick={() => { setNoting(picked); setBody(''); create.reset(); setPicked(null); }}><Icon name="note" />Ghi chú</button>
      <button type="button" onClick={() => { void navigator.clipboard?.writeText(citedCopy(picked.text, title, pageLabel)).then(() => setCopied(true)); }}><Icon name="copy" />{copied ? 'Đã chép' : 'Sao chép kèm nguồn'}</button>
    </div>}
    <Dialog title="Ghi chú cho đoạn đã chọn" description={`Trang ${pageLabel}. Chỉ bạn xem được ghi chú này.`} open={!!noting} pending={create.isPending} onOpenChange={open => { if (!open) setNoting(null); }} trigger={null}>
      {noting && <form className="admin-form" onSubmit={e => {
        e.preventDefault();
        create.mutate({ version_id: versionId, page_index: pageIndex, quote: noting.text, body: body.trim() || null, char_start: noting.offsets?.[0] ?? null, char_end: noting.offsets?.[1] ?? null }, { onSuccess: () => setNoting(null) });
      }}>
        <blockquote className="note-quote">{noting.text}</blockquote>
        <div className="form-field"><Label htmlFor={id}>Ghi chú của bạn</Label><textarea id={id} className="note-textarea" value={body} onChange={e => setBody(e.target.value)} maxLength={5000} rows={4} /></div>
        {create.isError && <p role="alert" className="form-error">{create.error instanceof ApiError ? create.error.message : 'Không lưu được ghi chú.'}</p>}
        <Button type="submit" disabled={create.isPending}>{create.isPending ? 'Đang lưu…' : 'Lưu ghi chú'}</Button>
      </form>}
    </Dialog>
  </>;
}
