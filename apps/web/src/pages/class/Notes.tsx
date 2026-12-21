import { useId, useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import { isUnauthorized } from '@/features/auth';
import { LoginRedirect, RetryError } from '@/components/feedback';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { fold } from '@/components/shell/CommandPalette';
import { useNotes, type Note } from '@/features/reader/api';
import { NoteList } from '@/features/reader/ReaderTools';
import type { ClassOutletContext } from './ClassLayout';

export function filterNotes(notes: Note[], text: string, materialId: string) {
  const words = fold(text).split(/\s+/).filter(Boolean);
  return notes.filter(note => (!materialId || note.material_id === materialId) && words.every(word => fold(`${note.quote ?? ''} ${note.body ?? ''} ${note.material_title ?? ''}`).includes(word)));
}

/** "Ghi chú của tôi" for this class: only the caller's notes (the server filters by owner). */
export function ClassNotes() {
  const { classroom } = useOutletContext<ClassOutletContext>();
  const notes = useNotes({ classId: classroom.id });
  const [text, setText] = useState('');
  const [material, setMaterial] = useState('');
  const id = useId();
  if (isUnauthorized(notes.error)) return <LoginRedirect />;
  const all = notes.data ?? [];
  const materials = [...new Map(all.filter(n => n.material_title).map(n => [n.material_id, n.material_title!])).entries()];
  return <section aria-labelledby="notes-heading">
    <h2 id="notes-heading" className="section-title" data-page-title="">Ghi chú của tôi</h2>
    <p className="metadata">Chỉ bạn xem được ghi chú và trang đã đánh dấu. Bôi đen một đoạn trong trình đọc rồi chọn “Ghi chú” để thêm.</p>
    {notes.isPending ? <p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải ghi chú…</p> : notes.isError ? <RetryError retry={() => void notes.refetch()} /> : <>
      {all.length > 0 && <div className="notes-filter">
        <div className="form-field"><Label htmlFor={`${id}-q`}>Tìm trong ghi chú</Label><Input id={`${id}-q`} value={text} onChange={e => setText(e.target.value)} /></div>
        {materials.length > 1 && <div className="form-field"><Label htmlFor={`${id}-m`}>Học liệu</Label><select id={`${id}-m`} className="notes-select" value={material} onChange={e => setMaterial(e.target.value)}><option value="">Tất cả học liệu</option>{materials.map(([mid, title]) => <option key={mid} value={mid}>{title}</option>)}</select></div>}
      </div>}
      <NoteList notes={filterNotes(all, text, material)} showTitle />
    </>}
  </section>;
}
