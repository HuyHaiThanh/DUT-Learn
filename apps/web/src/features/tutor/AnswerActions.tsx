import { useState } from 'react';
import { ApiError, apiFetch } from '@/api/client';
import { Icon } from '@/components/icons';
import type { NoteInput } from '@/features/reader/api';
import { askLecturer } from '@/features/questions/api';
import type { Citation, Message } from './api';

export type Reason = 'incorrect' | 'not_in_source' | 'unclear' | 'other';
export const REASON_LABEL: Record<Reason, string> = { incorrect: 'Sai kiến thức', not_in_source: 'Không có trong học liệu', unclear: 'Khó hiểu', other: 'Lý do khác' };

/** The answer with its numbered sources, for "Sao chép". */
export function answerCopy(content: string, cited: Citation[]) {
  if (!cited.length) return content.trim();
  const sources = cited.map(c => `[${c.label ?? c.ordinal}] ${c.material_title}, tr. ${c.page_label ?? c.page_index + 1}`);
  return `${content.trim()}\n\nNguồn:\n${sources.join('\n')}`;
}

/** Quick questions about the page being read (sent with `focus: 'page'`: answered from that page only). */
export function quickQuestions(title: string | undefined, pageLabel: string) {
  const where = title ? `trang ${pageLabel} của “${title}”` : `trang ${pageLabel}`;
  return [
    { label: 'Giải thích trang này', question: `Giải thích nội dung ${where}.` },
    { label: 'Cho một ví dụ', question: `Nêu một ví dụ có trong ${where} và giải thích ví dụ đó.` },
    { label: 'Tóm tắt ý chính', question: `${where[0].toUpperCase()}${where.slice(1)} nói về những ý chính nào?` },
  ];
}

/** `question` (the student's own question) turns on "Hỏi giảng viên", which attaches this answer. */
export function AnswerActions({ message, cited, versionId, pageIndex, question }: { message: Message; cited: Citation[]; versionId?: string; pageIndex: number; question?: string }) {
  const [rating, setRating] = useState<'helpful' | 'wrong' | null>(message.my_rating ?? null);
  const [reason, setReason] = useState<Reason | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [saved, setSaved] = useState<'idle' | 'saving' | 'saved'>('idle');
  async function rate(next: 'helpful' | 'wrong' | null, why: Reason | null = null) {
    if (busy) return;
    setBusy(true); setStatus('');
    try {
      if (next === null) await apiFetch<void>(`/tutor/messages/${message.id}/feedback`, { method: 'DELETE' });
      else await apiFetch(`/tutor/messages/${message.id}/feedback`, { method: 'PUT', body: JSON.stringify({ rating: next, reason: why }) });
      setRating(next); setReason(why);
      setStatus(next === null ? 'Đã bỏ đánh giá.' : 'Cảm ơn bạn đã đánh giá.');
    } catch (error) { setStatus(error instanceof ApiError ? error.message : 'Không gửi được đánh giá.'); }
    finally { setBusy(false); }
  }
  const text = message.content ?? '';
  return <div className="answer-actions">
    <div className="answer-action-row" role="group" aria-label="Thao tác với câu trả lời">
      <button type="button" onClick={() => { void navigator.clipboard?.writeText(answerCopy(text, cited)).then(() => setStatus('Đã chép câu trả lời kèm nguồn.')); }}><Icon name="copy" />Sao chép</button>
      {versionId && <button type="button" disabled={saved !== 'idle'} onClick={() => {
        setSaved('saving');
        const note: NoteInput = { version_id: versionId, page_index: pageIndex, body: text.slice(0, 5000), source_message_id: message.id };
        apiFetch('/me/notes', { method: 'POST', body: JSON.stringify(note) })
          .then(() => { setSaved('saved'); setStatus('Đã lưu vào ghi chú.'); })
          .catch((error: unknown) => { setSaved('idle'); setStatus(error instanceof ApiError ? error.message : 'Không lưu được ghi chú.'); });
      }}><Icon name="note" />{saved === 'saved' ? 'Đã lưu' : 'Lưu vào ghi chú'}</button>}
      <button type="button" aria-pressed={rating === 'helpful'} disabled={busy} onClick={() => void rate(rating === 'helpful' ? null : 'helpful')}><Icon name="thumbUp" />Hữu ích</button>
      <button type="button" aria-pressed={rating === 'wrong'} disabled={busy} onClick={() => void rate(rating === 'wrong' ? null : 'wrong')}><Icon name="thumbDown" />Chưa đúng</button>
      {question !== undefined && <button type="button" onClick={() => askLecturer({ title: question, pageIndex, tutorMessageId: message.id })}><Icon name="help" />Hỏi giảng viên</button>}
    </div>
    {rating === 'wrong' && <div className="answer-reasons" role="group" aria-label="Lý do chưa đúng">{(Object.keys(REASON_LABEL) as Reason[]).map(key => <button key={key} type="button" aria-pressed={reason === key} disabled={busy} onClick={() => void rate('wrong', key)}>{REASON_LABEL[key]}</button>)}</div>}
    <p className="sr-only" role="status" aria-live="polite">{status}</p>
    {status && <p className="metadata answer-status" aria-hidden="true">{status}</p>}
  </div>;
}
