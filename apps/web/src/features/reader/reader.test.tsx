import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ASK_EVENT, askTutor, citedCopy, hitPath, notePath, selectionOffsets } from './api';
import { Snippet } from './ReaderTools';
import { neighbours, readingOrder } from './ChapterNav';
import { filterNotes } from '@/pages/class/Notes';
import type { Note } from './api';

const lesson = (id: string, position: number, is_published = true) => ({ id, title: id, position, is_published });
const material = (id: string, lesson_id: string | null, active = true) => ({ id, title: id, lesson_id, active_version_id: active ? `v-${id}` : null });

describe('UX3 reader helpers', () => {
  it('links a hit or a note to its page and highlight', () => {
    expect(hitPath({ version_id: 'v', page_index: 4, hl_start: 10, hl_end: 16 })).toBe('/doc/v?page=5&hl=10-16');
    expect(hitPath({ version_id: 'v', page_index: 0, hl_start: null, hl_end: null })).toBe('/doc/v?page=1');
    expect(notePath({ version_id: 'v', page_index: 2, char_start: null, char_end: null })).toBe('/doc/v?page=3');
  });
  it('builds the tutor question and the cited copy', () => {
    const listener = vi.fn();
    window.addEventListener(ASK_EVENT, listener);
    askTutor('  Hàm   đệ quy\n gọi lại chính nó ');
    expect((listener.mock.calls[0][0] as CustomEvent<string>).detail).toBe('Giải thích đoạn: «Hàm đệ quy gọi lại chính nó»');
    window.removeEventListener(ASK_EVENT, listener);
    expect(citedCopy(' Mảng ', 'Giáo trình', '12')).toBe('«Mảng»\n— Giáo trình, tr. 12');
  });
  it('orders materials by lesson position, skipping drafts for students', () => {
    const lessons = [lesson('l2', 2), lesson('l1', 1), lesson('draft', 0, false)];
    const materials = [material('b', 'l2'), material('a', 'l1'), material('hidden', 'draft'), material('common', null), material('none', 'l1', false)];
    const order = readingOrder(lessons, materials, false);
    expect(order.map(m => m.id)).toEqual(['a', 'b', 'common']);
    expect(readingOrder(lessons, materials, true).map(m => m.id)).toEqual(['hidden', 'a', 'b', 'common']);
    expect(neighbours(order, 'b')).toEqual({ previous: order[0], next: order[2] });
    expect(neighbours(order, 'a').previous).toBeNull();
  });
  it('marks snippet spans and offsets a selection in code points', () => {
    const { container } = render(<p><Snippet text="gọi đệ quy" marks={[[4, 6], [7, 10]]} /></p>);
    expect([...container.querySelectorAll('mark')].map(m => m.textContent)).toEqual(['đệ', 'quy']);
    const root = document.createElement('div');
    root.textContent = '😀 abc def';
    document.body.append(root);
    const range = document.createRange();
    range.setStart(root.firstChild!, 3); range.setEnd(root.firstChild!, 6);
    const selection = window.getSelection()!;
    selection.removeAllRanges(); selection.addRange(range);
    expect(selection.toString()).toBe('abc');
    expect(selectionOffsets(root, selection)).toEqual([2, 5]);
    root.remove();
  });
  it('filters my notes by text without diacritics and by material', () => {
    const base: Omit<Note, 'id' | 'material_id' | 'body'> = { class_id: 'c', version_id: 'v', material_title: 'Giáo trình', page_index: 0, char_start: null, char_end: null, quote: null, kind: 'note', available: true, created_at: '', updated_at: '' };
    const notes: Note[] = [{ ...base, id: '1', material_id: 'm1', body: 'Ôn đệ quy' }, { ...base, id: '2', material_id: 'm2', body: 'Con trỏ' }];
    expect(filterNotes(notes, 'de quy', '').map(n => n.id)).toEqual(['1']);
    expect(filterNotes(notes, '', 'm2').map(n => n.id)).toEqual(['2']);
  });
});

describe('selection menu', () => {
  it('asks the tutor with the selected passage', async () => {
    const { SelectionMenu } = await import('./ReaderTools');
    const { QueryClient, QueryClientProvider } = await import('@tanstack/react-query');
    const root = { current: null as HTMLDivElement | null };
    const onAsk = vi.fn();
    const listener = vi.fn();
    window.addEventListener(ASK_EVENT, listener);
    render(<QueryClientProvider client={new QueryClient()}><div ref={el => { root.current = el; }}>Đệ quy là kỹ thuật hàm gọi lại chính nó.</div><SelectionMenu root={root} versionId="v" pageIndex={0} pageLabel="1" title="GT" onAsk={onAsk} /></QueryClientProvider>);
    const range = document.createRange();
    range.selectNodeContents(root.current!);
    window.getSelection()!.removeAllRanges(); window.getSelection()!.addRange(range);
    fireEvent.mouseUp(root.current!);
    fireEvent.click(await screen.findByRole('button', { name: 'Hỏi trợ giảng' }));
    expect((listener.mock.calls[0][0] as CustomEvent<string>).detail).toContain('«Đệ quy là kỹ thuật hàm gọi lại chính nó.»');
    expect(onAsk).toHaveBeenCalled();
    window.removeEventListener(ASK_EVENT, listener);
  });
});
