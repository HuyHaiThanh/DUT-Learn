import { useEffect, useId, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Icon } from '@/components/icons';
import type { AttemptResult, ReportReason, StudentQuestion } from './types';
import { OptionText, PracticeError, QuestionStem, SourceLink } from './parts';

/** UX7: one practice session, kept in sessionStorage so leaving the page does not lose it. */
export type Outcome = { status: 'skipped' } | { status: 'done'; result: AttemptResult };
export interface SessionState {
  ids: string[]; index: number; outcomes: Record<string, Outcome>;
  /** Attempts sent but not confirmed: the same key is replayed on retry (I7). */
  pending: Record<string, { response: string; idempotency_key: string }>;
  title: string;
}

export const SESSION_SIZE = 5;
const storageKey = (userId: string, classId: string) => `dutlearn:draft:${userId}:practice-session:${classId}`;

export function readSession(userId: string, classId: string): SessionState | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey(userId, classId)) ?? 'null') as SessionState | null;
    return value && Array.isArray(value.ids) && typeof value.index === 'number' && value.outcomes && value.pending ? value : null;
  } catch { return null; }
}

export function saveSession(userId: string, classId: string, state: SessionState | null) {
  if (state) sessionStorage.setItem(storageKey(userId, classId), JSON.stringify(state));
  else sessionStorage.removeItem(storageKey(userId, classId));
}

export function newSession(ids: string[], title: string): SessionState {
  return { ids, index: 0, outcomes: {}, pending: {}, title };
}

/** Not attempted first, then last answer wrong, then the rest, keeping the list order inside each group. */
export function pickQuestions(questions: StudentQuestion[], size = SESSION_SIZE): string[] {
  const rank = (q: StudentQuestion) => q.my_attempts === 0 ? 0 : q.my_last_correct === false ? 1 : 2;
  return [...questions].map((q, i) => ({ q, i })).sort((a, b) => rank(a.q) - rank(b.q) || a.i - b.i).slice(0, size).map(x => x.q.id);
}

const REASONS: { value: ReportReason; label: string }[] = [
  { value: 'wrong_key', label: 'Đáp án sai' },
  { value: 'unclear', label: 'Đề không rõ' },
  { value: 'off_topic', label: 'Không đúng nội dung học phần' },
  { value: 'other', label: 'Lý do khác' },
];

export function ReportButton({ questionId }: { questionId: string }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ReportReason>('wrong_key');
  const [note, setNote] = useState('');
  const [sent, setSent] = useState(false);
  const id = useId();
  const mutation = useMutation({
    mutationFn: () => apiFetch(`/practice/${questionId}/reports`, { method: 'POST', body: JSON.stringify({ reason, note: note.trim() || null }) }),
    onSuccess: () => { setSent(true); setOpen(false); },
  });
  if (sent) return <p role="status" className="metadata">Đã gửi báo lỗi. Giảng viên sẽ xem lại câu này.</p>;
  return <Dialog title="Báo câu hỏi lỗi" description="Giảng viên sẽ nhận thông báo và xem lại câu này." open={open} pending={mutation.isPending}
    onOpenChange={next => { setOpen(next); if (next) mutation.reset(); }} trigger={<Button variant="outline">Báo câu hỏi lỗi</Button>}>
    <form className="admin-form practice-form" aria-label="Báo câu hỏi lỗi" onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate(); }}>
      <fieldset disabled={mutation.isPending}>
        <div className="form-field"><Label htmlFor={`${id}-reason`}>Lý do</Label>
          <select id={`${id}-reason`} value={reason} onChange={e => setReason(e.target.value as ReportReason)}>{REASONS.map(r => <option key={r.value} value={r.value}>{r.label}</option>)}</select></div>
        <div className="form-field"><Label htmlFor={`${id}-note`}>Ghi chú (tùy chọn)</Label>
          <textarea id={`${id}-note`} maxLength={500} value={note} onChange={e => setNote(e.target.value)} /></div>
      </fieldset>
      <PracticeError error={mutation.error} />
      <Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang gửi…' : 'Gửi báo lỗi'}</Button>
    </form>
  </Dialog>;
}

function dotLabel(n: number, outcome: Outcome | undefined, current: boolean) {
  const state = !outcome ? (current ? 'đang làm' : 'chưa làm') : outcome.status === 'skipped' ? 'bỏ qua' : outcome.result.is_correct === null ? 'đã ghi nhận' : outcome.result.is_correct ? 'đúng' : 'sai';
  return `Câu ${n}: ${state}`;
}

function Dots({ state }: { state: SessionState }) {
  return <ol className="session-dots" aria-label="Tiến độ phiên">{state.ids.map((id, i) => {
    const outcome = state.outcomes[id];
    const tone = !outcome ? 'todo' : outcome.status === 'skipped' ? 'skip' : outcome.result.is_correct === false ? 'bad' : outcome.result.is_correct ? 'ok' : 'neutral';
    return <li key={id} className={`dot-${tone}${i === state.index ? ' is-current' : ''}`} aria-label={dotLabel(i + 1, outcome, i === state.index)} aria-current={i === state.index ? 'step' : undefined} />;
  })}</ol>;
}

function sourceHref(result: AttemptResult) {
  const s = result.source;
  return s ? `/doc/${s.version_id}?page=${s.page_index + 1}&hl=${s.char_start}-${s.char_end}` : null;
}

function Step({ question, state, onChange, n }: { question: StudentQuestion; state: SessionState; onChange: (next: SessionState) => void; n: number }) {
  const client = useQueryClient();
  const outcome = state.outcomes[question.id];
  const result = outcome?.status === 'done' ? outcome.result : null;
  const pending = state.pending[question.id];
  const [response, setResponse] = useState(pending?.response ?? '');
  const id = useId();
  const box = useRef<HTMLElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  const sent = useRef(false);
  const mutation = useMutation({
    mutationFn: (body: { response: string; idempotency_key: string }) => apiFetch<AttemptResult>(`/practice/${question.id}/attempts`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: data => {
      const latest = { ...state, pending: { ...state.pending }, outcomes: { ...state.outcomes, [question.id]: { status: 'done' as const, result: data } } };
      delete latest.pending[question.id];
      onChange(latest);
      void client.invalidateQueries({ queryKey: ['progress'] });
    },
    onSettled: () => { sent.current = false; },
  });
  useEffect(() => { if (result) next.current?.focus(); }, [result]);
  useEffect(() => { box.current?.focus(); }, []);
  const last = n === state.ids.length;
  function check() {
    if (sent.current || result || !response.trim()) return;
    sent.current = true;
    const body = pending && pending.response === response ? pending : { response, idempotency_key: crypto.randomUUID() };
    onChange({ ...state, pending: { ...state.pending, [question.id]: body } });
    mutation.mutate(body);
  }
  function advance(skip = false) {
    const outcomes = skip ? { ...state.outcomes, [question.id]: { status: 'skipped' as const } } : state.outcomes;
    onChange({ ...state, outcomes, index: state.index + 1 });
  }
  function onKeyDown(e: React.KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (target.tagName === 'TEXTAREA' || target.closest('[role="dialog"]')) return;
    if (!result && question.kind === 'mcq' && /^[1-9]$/.test(e.key) && Number(e.key) <= (question.options?.length ?? 0)) {
      e.preventDefault(); setResponse(String(Number(e.key) - 1));
    } else if (e.key === 'Enter' && target.tagName !== 'BUTTON' && target.tagName !== 'A') {
      e.preventDefault();
      if (result) advance(); else check();
    }
  }
  const href = result ? sourceHref(result) : null;
  return <article className="practice-card session-step" ref={box} tabIndex={-1} onKeyDown={onKeyDown} aria-label={`Câu ${n} trên ${state.ids.length}`}>
    <p className="metadata">Câu {n}/{state.ids.length} · {question.kind === 'mcq' ? 'Trắc nghiệm — phím 1–' + (question.options?.length ?? 0) + ' để chọn, Enter để kiểm tra' : 'Tự luận ngắn'}</p>
    {question.kind === 'short' && <div className="practice-prompt"><QuestionStem text={question.stem} /></div>}
    <form onSubmit={e => { e.preventDefault(); check(); }}>
      {question.kind === 'mcq'
        ? <fieldset disabled={!!result || mutation.isPending}><legend><QuestionStem text={question.stem} /></legend>{question.options?.map((option, i) => {
          const keyed = result && Number(result.answer_key) === i;
          const picked = response === String(i);
          return <label className={`practice-radio${result && keyed ? ' is-key' : ''}${result && picked && !keyed ? ' is-wrong' : ''}`} key={i}>
            <input type="radio" name={id} checked={picked} onChange={() => setResponse(String(i))} />
            <span className="option-letter" aria-hidden="true">{i + 1}</span><span className="practice-option-content"><OptionText text={option} /></span>
          </label>;
        })}</fieldset>
        : <div className="form-field"><Label htmlFor={id}>Câu trả lời</Label><textarea id={id} required maxLength={5000} disabled={!!result || mutation.isPending} value={response} onChange={e => setResponse(e.target.value)} /></div>}
      {!result && <div className="practice-actions">
        <Button type="submit" disabled={mutation.isPending || !response.trim()}>{mutation.isPending ? 'Đang kiểm tra…' : 'Kiểm tra'}</Button>
        <Button type="button" variant="outline" disabled={mutation.isPending} onClick={() => advance(true)}>Bỏ qua</Button>
      </div>}
    </form>
    <PracticeError error={mutation.error} />
    {result && <div className={`practice-result result-${result.is_correct === null ? 'neutral' : result.is_correct ? 'ok' : 'bad'}`} role="region" aria-label="Kết quả câu này">
      <p className={`row-title${result.is_correct === null ? '' : result.is_correct ? ' practice-correct' : ' practice-incorrect'}`}>{result.is_correct === null ? 'Đã ghi nhận câu trả lời' : <><Icon name={result.is_correct ? 'check' : 'close'} />{result.is_correct ? 'Đúng' : 'Chưa đúng'}</>}</p>
      <p><strong>{question.kind === 'mcq' ? 'Đáp án đúng' : 'Đáp án mẫu'}</strong></p><QuestionStem text={question.kind === 'mcq' ? question.options?.[Number(result.answer_key)] ?? result.answer_key : result.answer_key} />
      {result.explanation.trim() && <><p><strong>Giải thích</strong></p><QuestionStem text={result.explanation} /></>}
      {question.kind === 'short' && <p>Câu tự luận không chấm tự động; hãy tự đối chiếu với đáp án mẫu.</p>}
      <div className="practice-actions">
        <Button ref={next} onClick={() => advance()}>{last ? 'Xem kết quả' : 'Câu tiếp'}</Button>
        {href && <SourceLink to={href}>Xem lại trong học liệu</SourceLink>}
        <ReportButton questionId={question.id} />
      </div>
    </div>}
  </article>;
}

function Summary({ state, questions, onReview, onNew, onExit }: { state: SessionState; questions: Map<string, StudentQuestion>; onReview: (ids: string[]) => void; onNew: () => void; onExit: () => void }) {
  const done = state.ids.map(id => ({ id, outcome: state.outcomes[id] }));
  const graded = done.filter(d => d.outcome?.status === 'done' && d.outcome.result.is_correct !== null);
  const correct = graded.filter(d => d.outcome?.status === 'done' && d.outcome.result.is_correct).length;
  const wrong = done.filter(d => d.outcome?.status === 'done' && d.outcome.result.is_correct === false);
  const skipped = done.filter(d => !d.outcome || d.outcome.status === 'skipped').length;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  return <section className="practice-card session-summary" aria-labelledby="session-summary-title">
    <h3 id="session-summary-title" ref={heading} tabIndex={-1} className="session-score">{graded.length ? `Đúng ${correct}/${graded.length} câu` : 'Chưa có câu nào được chấm'}</h3>
    <Dots state={{ ...state, index: -1 }} />
    {skipped > 0 && <p className="metadata">Bỏ qua {skipped} câu.</p>}
    {wrong.length > 0 ? <><p className="row-title">Các câu chưa đúng</p><ul className="session-wrong">{wrong.map(({ id, outcome }) => {
      const q = questions.get(id);
      const href = outcome?.status === 'done' ? sourceHref(outcome.result) : null;
      return <li key={id}><div className="practice-preview"><QuestionStem text={q?.stem ?? 'Câu không còn được dùng'} /></div>{href && <SourceLink to={href}>Xem lại trong học liệu</SourceLink>}</li>;
    })}</ul></> : graded.length > 0 && <p>Bạn làm đúng tất cả các câu đã chấm.</p>}
    <div className="practice-actions">
      {wrong.length > 0 && <Button onClick={() => onReview(wrong.map(w => w.id))}>Ôn lại các câu sai</Button>}
      <Button variant={wrong.length ? 'outline' : 'default'} onClick={onNew}>Phiên mới</Button>
      <Button variant="outline" onClick={onExit}>Về danh sách câu</Button>
    </div>
  </section>;
}

export function PracticeSession({ state, questions, onChange, onNew, onExit }: { state: SessionState; questions: Map<string, StudentQuestion>; onChange: (next: SessionState) => void; onNew: () => void; onExit: () => void }) {
  const client = useQueryClient();
  const finished = state.index >= state.ids.length;
  useEffect(() => { if (finished) void client.invalidateQueries({ queryKey: ['practice'] }); }, [finished, client]);
  if (finished) return <Summary state={state} questions={questions} onReview={ids => onChange(newSession(ids, 'Ôn lại câu sai'))} onNew={onNew} onExit={onExit} />;
  const id = state.ids[state.index];
  const question = questions.get(id);
  return <section className="practice-session" aria-label={state.title}>
    <div className="session-head"><p className="row-title">{state.title}</p><Button variant="outline" onClick={onExit}>Kết thúc phiên</Button></div>
    <Dots state={state} />
    {question
      ? <Step key={id} question={question} state={state} onChange={onChange} n={state.index + 1} />
      : <article className="practice-card"><p>Câu này không còn được dùng.</p><Button onClick={() => onChange({ ...state, outcomes: { ...state.outcomes, [id]: { status: 'skipped' } }, index: state.index + 1 })}>Câu tiếp</Button></article>}
  </section>;
}

