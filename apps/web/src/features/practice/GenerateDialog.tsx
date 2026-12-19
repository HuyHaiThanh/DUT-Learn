import { useId, useRef, useState } from 'react';
import * as Dialog from '@radix-ui/react-dialog';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/api/client';
import { MaterialError, useMaterials } from '@/features/materials';
import { useOutline, type OutlineItem } from '@/features/outline';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { LecturerQuestion } from './types';

interface GenerateResult { created: LecturerQuestion[]; requested: number; skipped: number; model: string; prompt_version: string }

function generationError(error: Error | null) {
  if (error instanceof ApiError) {
    if (error.status === 503 && error.code === 'embedding_unavailable') return 'Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau.';
    if (error.status === 503) return 'Trợ giảng AI đang tắt. Thử lại sau.';
    if (error.status === 504) return 'AI phản hồi quá lâu. Thử lại với ít câu hơn.';
    if (error.status === 429) return 'AI đang bận. Thử lại sau ít phút.';
  }
  return error instanceof ApiError ? error.message : 'Không thể kết nối máy chủ. Vui lòng thử lại.';
}

const MAX_PAGES = 30;

/**
 * Parts and chapters, each capped at 30 pages. A chapter longer than that also lists its
 * sections, so its later pages can still be chosen from the table of contents.
 */
function outlineSections(entries: OutlineItem[]) {
  const sections = [];
  let capped = false;
  for (const entry of entries) {
    const from = entry.page_index + 1;
    const to = Math.min(entry.page_end + 1, entry.page_index + MAX_PAGES);
    if (entry.level === 2) capped = to < entry.page_end + 1;
    else if (entry.level < 2) capped = false;
    if (entry.level <= 2 || (entry.level === 3 && capped)) sections.push({ ...entry, from, to });
  }
  return sections;
}

export function GenerateDialog({ classId }: { classId: string }) {
  const [open, setOpen] = useState(false);
  const [materialId, setMaterialId] = useState('');
  const [pageFrom, setPageFrom] = useState(1);
  const [pageTo, setPageTo] = useState(10);
  const [count, setCount] = useState(3);
  const [notice, setNotice] = useState('');
  const [empty, setEmpty] = useState(false);
  const pending = useRef(false);
  const id = useId();
  const materials = useMaterials(classId, 'lecturer');
  const published = (materials.isError ? undefined : materials.data)?.filter(m => m.active_version_id) ?? [];
  const material = published.find(m => m.id === materialId) ?? published[0];
  const selected = material?.id ?? '';
  const pages = material?.page_count ?? null;
  // Chapters from the material's own table of contents fill in the page range (at most 30 pages).
  const outline = useOutline(open ? material?.active_version_id : null);
  const sections = outlineSections(outline.data ?? []);
  // A short material: bring the default range (1–10) inside it when it is chosen or its size arrives.
  const [fittedTo, setFittedTo] = useState('');
  if (pages !== null && fittedTo !== `${selected}:${pages}`) {
    setFittedTo(`${selected}:${pages}`);
    if (pageTo > pages) setPageTo(pages);
    if (pageFrom > pages) setPageFrom(1);
  }
  const section = sections.findIndex(s => s.from === pageFrom && s.to === pageTo);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => apiFetch<GenerateResult>(`/classes/${classId}/practice/generate`, {
      method: 'POST', body: JSON.stringify({ material_id: selected, page_from: pageFrom, page_to: pageTo, count }),
    }),
    onSuccess: async data => {
      await client.invalidateQueries({ queryKey: ['practice', classId] });
      if (!data.created.length) { setEmpty(true); return; }
      setOpen(false);
      setNotice(`Đã tạo ${data.created.length} câu nháp.${data.skipped > 0 ? ` Bỏ qua ${data.skipped} đoạn không tạo được câu hợp lệ.` : ''}`);
    },
    onSettled: () => { pending.current = false; },
  });
  // Say why "Tạo câu nháp" is off instead of leaving a greyed-out button.
  const problem = ![pageFrom, pageTo, count].every(Number.isInteger) ? 'Nhập đủ số trang và số câu.'
    : pageFrom < 1 ? 'Trang bắt đầu từ 1.'
    : pages !== null && pageFrom > pages ? `Học liệu chỉ có ${pages} trang.`
    : pageTo < pageFrom ? '"Đến trang" phải không nhỏ hơn "Từ trang".'
    : pageTo - pageFrom > 29 ? 'Mỗi lần chọn tối đa 30 trang.'
    : pages !== null && pageTo > pages ? `Học liệu chỉ có ${pages} trang.`
    : count < 1 || count > 5 ? 'Số câu từ 1 đến 5.' : '';
  const valid = !problem;
  return <div className="practice-generate">
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild><Button variant="outline" className="practice-ai">AI đề xuất câu hỏi</Button></Dialog.Trigger>
      <Dialog.Portal><Dialog.Overlay className="admin-dialog-overlay" /><Dialog.Content className="admin-dialog practice-generate-dialog" aria-busy={mutation.isPending} onInteractOutside={e => { if (mutation.isPending) e.preventDefault(); }}>
        <Dialog.Title className="row-title">AI đề xuất câu hỏi</Dialog.Title>
        <Dialog.Description className="metadata">Chọn học liệu, khoảng trang và số câu cần soạn.</Dialog.Description>
        <form className="admin-form" onSubmit={e => { e.preventDefault(); if (pending.current || !selected || !valid) return; pending.current = true; setEmpty(false); setNotice(''); mutation.mutate(); }}>
          <fieldset disabled={mutation.isPending}>
            <div className="form-field"><Label htmlFor={`${id}-material`}>Học liệu</Label><select id={`${id}-material`} required value={selected} onChange={e => setMaterialId(e.target.value)}>{published.map(m => <option key={m.id} value={m.id}>{m.title}</option>)}</select></div>
            {materials.isPending ? <p role="status">Đang tải học liệu…</p> : !materials.isError && !published.length && <p>Lớp chưa có học liệu đã công bố.</p>}
            <MaterialError error={materials.error} />
            {materials.isError && <Button type="button" variant="outline" onClick={() => void materials.refetch()}>Thử tải lại học liệu</Button>}
            {sections.length > 0 && <div className="form-field"><Label htmlFor={`${id}-section`}>Theo mục lục</Label><select id={`${id}-section`} value={section < 0 ? '' : String(section)} onChange={e => { const chosen = sections[Number(e.target.value)]; if (chosen) { setPageFrom(chosen.from); setPageTo(chosen.to); } }}><option value="">Tự chọn khoảng trang</option>{sections.map((s, i) => <option key={i} value={i}>{`${'— '.repeat(s.level - 1)}${s.title} (tr. ${s.from === s.to ? s.from : `${s.from}–${s.to}`}${s.to < s.page_end + 1 ? ', 30 trang đầu' : ''})`}</option>)}</select></div>}
            <div className="practice-page-range">{([{ name: 'Từ trang', key: 'from', value: pageFrom, change: setPageFrom, min: 1, max: pages ?? undefined }, { name: 'Đến trang', key: 'to', value: pageTo, change: setPageTo, min: pageFrom, max: pages === null ? pageFrom + 29 : Math.min(pageFrom + 29, pages) }, { name: 'Số câu', key: 'count', value: count, change: setCount, min: 1, max: 5 }]).map(field => <div className="form-field" key={field.key}><Label htmlFor={`${id}-${field.key}`}>{field.name}</Label><Input id={`${id}-${field.key}`} type="number" required step={1} min={field.min} max={field.max} value={Number.isNaN(field.value) ? '' : field.value} onChange={e => field.change(e.target.valueAsNumber)} aria-describedby={field.key === 'count' ? undefined : `${id}-range`} /></div>)}</div>
            <p id={`${id}-range`} className="metadata">{pages !== null ? `Học liệu có ${pages} trang. ` : ''}Mỗi lần chọn tối đa 30 trang; nên bỏ qua trang bìa và mục lục.</p>
            {problem && <p className="form-error" role="status">{problem}</p>}
          </fieldset>
          <p className="metadata">AI soạn câu nháp từ học liệu. Sinh viên chỉ thấy câu sau khi bạn kiểm tra, duyệt và công bố.</p>
          {mutation.isPending && <p aria-live="polite">Đang soạn câu hỏi… có thể mất đến một phút</p>}
          {empty && <p role="alert">AI chưa tạo được câu hợp lệ từ khoảng trang này. Hãy thử khoảng trang khác.</p>}
          {mutation.error && <p role="alert" className="form-error">{generationError(mutation.error)}</p>}
          <Button type="submit" disabled={mutation.isPending || !selected || !valid}>Tạo câu nháp</Button>
        </form>
        <Dialog.Close asChild><Button variant="outline" disabled={mutation.isPending}>Hủy</Button></Dialog.Close>
      </Dialog.Content></Dialog.Portal>
    </Dialog.Root>
    {!open && (mutation.isPending || empty || mutation.error) && <div>
      {mutation.isPending && <p role="status" aria-live="polite">Đang soạn câu hỏi… có thể mất đến một phút</p>}
      {empty && <p role="alert">AI chưa tạo được câu hợp lệ từ khoảng trang này. Hãy thử khoảng trang khác.</p>}
      {mutation.error && <p role="alert" className="form-error">{generationError(mutation.error)}</p>}
      <Button variant="outline" onClick={() => setOpen(true)}>Mở lại đề xuất câu hỏi</Button>
    </div>}
    {notice && <p role="status">{notice}</p>}
  </div>;
}
