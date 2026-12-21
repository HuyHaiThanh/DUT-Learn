import { useId, useState } from 'react';
import { Link, useOutletContext, useParams } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { isUnauthorized } from '@/features/auth';
import { LoginRedirect, RetryError } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Icon } from '@/components/icons';
import { fold } from '@/components/shell/CommandPalette';
import { STATUS_LABEL, questionPath, useQuestion, useQuestionMutations, useQuestions, type QuestionDetail, type QuestionFilter, type QuestionSummary } from '@/features/questions/api';
import type { ClassOutletContext } from './ClassLayout';

const FILTERS: [QuestionFilter, string][] = [['all', 'Tất cả'], ['open', 'Chưa trả lời'], ['answered', 'Đã trả lời'], ['mine', 'Của tôi']];
const when = (iso: string) => new Date(iso).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

/** Pinned first, then newest. */
export function sortQuestions(items: QuestionSummary[]) {
  return [...items].sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.created_at.localeCompare(a.created_at));
}

export function filterQuestions(items: QuestionSummary[], text: string) {
  const words = fold(text).split(/\s+/).filter(Boolean);
  return items.filter(q => words.every(w => fold(`${q.title} ${q.material_title ?? ''}`).includes(w)));
}

function Badges({ q }: { q: QuestionSummary }) {
  return <span className="question-badges">
    <span className={`question-status question-${q.status}`}>{STATUS_LABEL[q.status]}</span>
    {q.visibility === 'private' && <span className="question-tag"><Icon name="lock" />Riêng với giảng viên</span>}
    {q.pinned && <span className="question-tag"><Icon name="pin" />Đã ghim</span>}
    {q.hidden && <span className="question-tag">Đã ẩn</span>}
  </span>;
}

export function Questions() {
  const { classroom } = useOutletContext<ClassOutletContext>();
  const { questionId } = useParams();
  const lecturer = classroom.role === 'lecturer';
  const [filter, setFilter] = useState<QuestionFilter>(lecturer ? 'open' : 'all');
  const [material, setMaterial] = useState('');
  const [text, setText] = useState('');
  const list = useQuestions(classroom.id, filter, material);
  const id = useId();
  if (isUnauthorized(list.error)) return <LoginRedirect />;
  const items = sortQuestions(filterQuestions(list.data ?? [], text));
  const materials = [...new Map((list.data ?? []).filter(q => q.material_id && q.material_title).map(q => [q.material_id!, q.material_title!])).entries()];
  return <section aria-labelledby="questions-heading" className={`questions-page${questionId ? ' has-detail' : ''}`}>
    <div className="questions-list">
      <h2 id="questions-heading" className="section-title" data-page-title="">Hỏi đáp</h2>
      <p className="metadata">{lecturer ? 'Câu hỏi sinh viên gửi giảng viên. Câu "Riêng với giảng viên" chỉ bạn và người hỏi xem được.' : 'Hỏi giảng viên từ trình đọc: bôi đen một đoạn rồi chọn “Hỏi giảng viên”, hoặc từ câu trả lời của trợ giảng.'}</p>
      <div className="question-filters" role="group" aria-label="Lọc câu hỏi">
        {FILTERS.filter(([key]) => !lecturer || key !== 'mine').map(([key, label]) => <button key={key} type="button" className="chip" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}
      </div>
      <div className="notes-filter">
        <div className="form-field"><Label htmlFor={`${id}-q`}>Tìm câu hỏi</Label><Input id={`${id}-q`} value={text} onChange={e => setText(e.target.value)} /></div>
        {(materials.length > 1 || material) && <div className="form-field"><Label htmlFor={`${id}-m`}>Học liệu</Label><select id={`${id}-m`} className="notes-select" value={material} onChange={e => setMaterial(e.target.value)}><option value="">Tất cả học liệu</option>{materials.map(([mid, title]) => <option key={mid} value={mid}>{title}</option>)}</select></div>}
      </div>
      {list.isPending ? <p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải câu hỏi…</p>
        : list.isError ? <RetryError retry={() => void list.refetch()} />
        : items.length === 0 ? <p className="state-panel">{filter === 'open' ? 'Không còn câu hỏi chưa trả lời.' : 'Chưa có câu hỏi nào.'}</p>
        : <ul className="question-items">{items.map(q => <li key={q.id}>
          <Link to={questionPath(classroom.id, q.id)} className="question-item" aria-current={q.id === questionId ? 'page' : undefined}>
            <span className="row-title">{q.title}</span>
            <Badges q={q} />
            <span className="metadata">{q.author_name} · {when(q.created_at)}{q.material_title ? ` · ${q.material_title}${q.page_index != null ? `, tr. ${q.page_index + 1}` : ''}` : ''}{q.reply_count ? ` · ${q.reply_count} trả lời` : ''}{q.votes ? ` · ${q.votes} cũng thắc mắc` : ''}</span>
          </Link></li>)}</ul>}
    </div>
    <div className="questions-detail">{questionId ? <QuestionView key={questionId} id={questionId} classId={classroom.id} /> : <p className="state-panel questions-empty">Chọn một câu hỏi để xem.</p>}</div>
  </section>;
}

function QuestionView({ id, classId }: { id: string; classId: string }) {
  const question = useQuestion(id);
  const back = <Link className="questions-back" to={`/lop/${classId}/hoi-dap`}><span aria-hidden="true">← </span>Danh sách câu hỏi</Link>;
  if (isUnauthorized(question.error)) return <LoginRedirect />;
  if (question.error instanceof ApiError && question.error.status === 404) return <div className="state-panel">{back}<p role="alert">Không tìm thấy câu hỏi hoặc bạn không còn quyền xem.</p></div>;
  if (question.isError) return <RetryError retry={() => void question.refetch()} />;
  if (!question.data) return <p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải…</p>;
  return <article className="question-detail" aria-labelledby="question-title">{back}<Detail q={question.data} /></article>;
}

function Detail({ q }: { q: QuestionDetail }) {
  const actions = useQuestionMutations(q.id);
  const [reply, setReply] = useState('');
  const id = useId();
  const lecturer = q.viewer === 'lecturer';
  const canReply = lecturer || q.viewer === 'author';
  const failed = [actions.reply, actions.update, actions.vote, actions.endorse].find(m => m.isError)?.error;
  return <>
    <h3 id="question-title" className="question-title">{q.title}</h3>
    <Badges q={q} />
    <p className="metadata">{q.author_name}{q.anonymous && q.viewer !== 'student' ? ' (ẩn tên với các bạn khác)' : ''} · {when(q.created_at)}</p>
    {q.body && <p className="question-body">{q.body}</p>}
    {(q.quote || q.material_title || q.version_id) && <div className="question-source">
      {q.quote && <blockquote className="note-quote">{q.quote}</blockquote>}
      {q.source_available && q.version_id ? <Link to={`/doc/${q.version_id}?page=${(q.page_index ?? 0) + 1}`}><Icon name="book" />{q.material_title}{q.page_index != null ? `, trang ${q.page_index + 1}` : ''}</Link> : <p className="metadata">Nguồn không còn khả dụng.</p>}
    </div>}
    {q.tutor_snapshot && <section className="question-snapshot" aria-label="Câu trả lời của trợ giảng đã đính kèm">
      <p className="question-snapshot-head"><Icon name="spark" />Câu trả lời của trợ giảng (người hỏi đính kèm)</p>
      {q.tutor_snapshot.content != null ? <p className="question-body">{q.tutor_snapshot.content}</p> : <p className="metadata">Nội dung không còn hiển thị vì một nguồn của nó không còn khả dụng.</p>}
      {q.tutor_snapshot.sources.length > 0 && <ul className="question-snapshot-sources">{q.tutor_snapshot.sources.map((s, i) => <li key={i}>{s.available && s.version_id && s.page_index != null ? <Link to={`/doc/${s.version_id}?page=${s.page_index + 1}`}>{s.material_title}, tr. {s.page_label ?? s.page_index + 1}</Link> : <span className="metadata">Nguồn không còn khả dụng</span>}</li>)}</ul>}
    </section>}
    <div className="question-actions" role="group" aria-label="Thao tác">
      {q.visibility === 'class' && !lecturer && !q.mine && <button type="button" className="chip" aria-pressed={q.voted} disabled={actions.vote.isPending} onClick={() => actions.vote.mutate(!q.voted)}>Tôi cũng thắc mắc · {q.votes}</button>}
      {lecturer && <>
        <button type="button" className="chip" disabled={actions.update.isPending} onClick={() => actions.update.mutate({ status: q.status === 'resolved' ? 'answered' : 'resolved' })}>{q.status === 'resolved' ? 'Mở lại' : 'Đánh dấu đã giải quyết'}</button>
        <button type="button" className="chip" aria-pressed={q.pinned} disabled={actions.update.isPending} onClick={() => actions.update.mutate({ pinned: !q.pinned })}>{q.pinned ? 'Bỏ ghim' : 'Ghim'}</button>
        <button type="button" className="chip" aria-pressed={q.hidden} disabled={actions.update.isPending} onClick={() => actions.update.mutate({ hidden: !q.hidden })}>{q.hidden ? 'Hiện lại với lớp' : 'Ẩn với lớp'}</button>
      </>}
    </div>
    {failed && <p role="alert" className="form-error">{failed instanceof ApiError ? failed.message : 'Không thực hiện được. Hãy thử lại.'}</p>}
    <h4 className="question-replies-head">{q.replies.length ? `${q.replies.length} trả lời` : 'Chưa có trả lời'}</h4>
    <ol className="question-replies">{q.replies.map(r => <li key={r.id} className={r.by_lecturer ? 'by-lecturer' : undefined}>
      <p className="metadata"><strong>{r.author_name}</strong>{r.by_lecturer && <span className="question-tag">Giảng viên</span>}{r.is_endorsed && <span className="question-tag question-endorsed"><Icon name="check" />Đã xác nhận</span>} · {when(r.created_at)}</p>
      <p className="question-body">{r.body}</p>
      {lecturer && <button type="button" className="link-button" disabled={actions.endorse.isPending} onClick={() => actions.endorse.mutate(r.id)}>{r.is_endorsed ? 'Bỏ xác nhận' : 'Xác nhận câu trả lời'}</button>}
    </li>)}</ol>
    {canReply && <form className="admin-form question-reply" onSubmit={e => { e.preventDefault(); if (reply.trim()) actions.reply.mutate(reply.trim(), { onSuccess: () => setReply('') }); }}>
      <div className="form-field"><Label htmlFor={`${id}-r`}>{lecturer ? 'Trả lời' : 'Hỏi thêm'}</Label><textarea id={`${id}-r`} className="note-textarea" value={reply} onChange={e => setReply(e.target.value)} maxLength={5000} rows={3} /></div>
      <Button type="submit" disabled={actions.reply.isPending || !reply.trim()}>{actions.reply.isPending ? 'Đang gửi…' : 'Gửi'}</Button>
    </form>}
    {q.hidden && !lecturer && <p className="metadata">Giảng viên đã ẩn câu hỏi này với lớp; bạn vẫn xem được vì là người hỏi.</p>}
  </>;
}
