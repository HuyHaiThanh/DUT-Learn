import { useEffect, useId, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ASK_LECTURER_EVENT, createQuestion, draftTitle, questionPath, type AskLecturerDetail, type QuestionDetail, type Visibility } from './api';

/** The "Hỏi giảng viên" dialog for a student in the reader. Prefilled from the passage or the tutor's answer. */
export function AskLecturerDialog({ classId, versionId, pageLabel }: { classId: string; versionId: string; pageLabel: (pageIndex: number) => string }) {
  const [draft, setDraft] = useState<AskLecturerDetail | null>(null);
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [visibility, setVisibility] = useState<Visibility>('private');
  const [anonymous, setAnonymous] = useState(false);
  const [attach, setAttach] = useState(true);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState<QuestionDetail | null>(null);
  const client = useQueryClient();
  const id = useId();
  useEffect(() => {
    function open(event: Event) {
      const detail = (event as CustomEvent<AskLecturerDetail>).detail ?? {};
      setDraft(detail); setTitle(draftTitle(detail.title ?? '')); setBody(''); setVisibility('private'); setAnonymous(false); setAttach(true); setError(''); setSent(null);
    }
    window.addEventListener(ASK_LECTURER_EVENT, open);
    return () => window.removeEventListener(ASK_LECTURER_EVENT, open);
  }, []);
  async function submit() {
    if (!draft || pending) return;
    setPending(true); setError('');
    try {
      const question = await createQuestion(classId, {
        title: title.trim(), body: body.trim(), visibility, anonymous: visibility === 'class' && anonymous,
        version_id: versionId, page_index: draft.pageIndex, quote: draft.quote?.slice(0, 1000) || undefined,
        tutor_message_id: attach ? draft.tutorMessageId : undefined,
      });
      setSent(question);
      void client.invalidateQueries({ queryKey: ['questions', classId] });
    } catch (e) { setError(e instanceof ApiError ? e.message : 'Không gửi được câu hỏi.'); }
    finally { setPending(false); }
  }
  const where = draft?.pageIndex != null ? `Trang ${pageLabel(draft.pageIndex)}` : 'Học liệu đang đọc';
  return <Dialog title="Hỏi giảng viên" description={sent ? 'Câu hỏi đã được gửi. Bạn sẽ nhận thông báo khi giảng viên trả lời.' : `${where}. Giảng viên của lớp sẽ nhận được câu hỏi.`} open={!!draft} pending={pending} onOpenChange={open => { if (!open) setDraft(null); }} trigger={null}>
    {sent ? <p><Link to={questionPath(classId, sent.id)} onClick={() => setDraft(null)}>Xem câu hỏi trong mục Hỏi đáp</Link></p> : draft && <form className="admin-form" onSubmit={e => { e.preventDefault(); void submit(); }}>
      {draft.quote && <blockquote className="note-quote">{draft.quote}</blockquote>}
      <div className="form-field"><Label htmlFor={`${id}-t`}>Tiêu đề</Label><Input id={`${id}-t`} value={title} onChange={e => setTitle(e.target.value)} maxLength={200} required /></div>
      <div className="form-field"><Label htmlFor={`${id}-b`}>Nội dung</Label><textarea id={`${id}-b`} className="note-textarea" value={body} onChange={e => setBody(e.target.value)} maxLength={5000} rows={4} placeholder="Em chưa hiểu chỗ nào, đã thử gì…" /></div>
      <fieldset className="question-visibility"><legend>Ai xem được</legend>
        <label><input type="radio" name={`${id}-v`} checked={visibility === 'private'} onChange={() => setVisibility('private')} /> Riêng với giảng viên</label>
        <label><input type="radio" name={`${id}-v`} checked={visibility === 'class'} onChange={() => setVisibility('class')} /> Cả lớp (bạn cùng lớp có thể cùng theo dõi)</label>
        {visibility === 'class' && <label><input type="checkbox" checked={anonymous} onChange={e => setAnonymous(e.target.checked)} /> Ẩn tên với các bạn khác (giảng viên vẫn thấy)</label>}
      </fieldset>
      {draft.tutorMessageId && <label className="question-attach"><input type="checkbox" checked={attach} onChange={e => setAttach(e.target.checked)} /> Đính kèm câu trả lời của trợ giảng</label>}
      {error && <p role="alert" className="form-error">{error}</p>}
      <Button type="submit" disabled={pending || !title.trim()}>{pending ? 'Đang gửi…' : 'Gửi câu hỏi'}</Button>
    </form>}
  </Dialog>;
}
