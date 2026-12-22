import { formatDateTime } from '@/lib/datetime';
import { useEffect, useId, useRef, useState } from 'react';
import { ConfirmAction } from '@/features/crud';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import type { Lesson } from '@/api/types';
import { RetryError } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Icon } from '@/components/icons';
import { StatusPill } from '@/components/StatusPill';
import type { AttemptResult, LecturerQuestion, PracticeReport, QuestionBody, StudentQuestion } from './types';
import { PracticeSession, SESSION_SIZE, type SessionState, newSession, pickQuestions, readSession, saveSession } from './Session';
import { GenerateDialog } from './GenerateDialog';
import { OptionText, PracticeError, QuestionStem, SourceLink } from './parts';
import './practice.css';



function QuestionDialog({ classId, lessons, question }: { classId: string; lessons: Lesson[]; question?: LecturerQuestion }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<'mcq' | 'short'>('mcq');
  const [stem, setStem] = useState('');
  const [options, setOptions] = useState(['', '']);
  const [answer, setAnswer] = useState('0');
  const [sample, setSample] = useState('');
  const [explanation, setExplanation] = useState('');
  const [lesson, setLesson] = useState('');
  const id = useId();
  const client = useQueryClient();
  const title = question ? 'Sửa' : 'Thêm câu hỏi';
  const mutation = useMutation({
    mutationFn: (body: QuestionBody) => apiFetch<LecturerQuestion>(question ? `/practice/${question.id}` : `/classes/${classId}/practice`, { method: question ? 'PATCH' : 'POST', body: JSON.stringify(body) }),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['practice', classId] }); setOpen(false); },
  });
  function changeOpen(next: boolean) {
    setOpen(next);
    if (next) {
      setKind(question?.kind ?? 'mcq'); setStem(question?.stem ?? ''); setOptions(question?.options ?? ['', '']);
      setAnswer(question?.kind === 'mcq' ? question.answer_key : '0'); setSample(question?.kind === 'short' ? question.answer_key : '');
      setExplanation(question?.explanation ?? ''); setLesson(question?.lesson_id ?? ''); mutation.reset();
    }
  }
  const validOptions = options.every(o => o.trim()) && new Set(options.map(o => o.trim())).size === options.length;
  return <Dialog title={title} description={question?.status === 'published' ? 'Câu đang dùng sẽ được thay bằng phiên bản mới; các lần làm cũ giữ nguyên đề cũ.' : 'Soạn câu luyện tập.'} trigger={<Button variant={question ? 'outline' : 'default'}>{title}</Button>} open={open} onOpenChange={changeOpen} pending={mutation.isPending}>
    <form className="admin-form practice-form" aria-label={title} onSubmit={e => { e.preventDefault(); if (!mutation.isPending) mutation.mutate({ kind, stem, options: kind === 'mcq' ? options : null, answer_key: kind === 'mcq' ? answer : sample, explanation, lesson_id: lesson || null }); }}>
      <fieldset disabled={mutation.isPending}>
        <div className="form-field"><Label htmlFor={`${id}-kind`}>Loại</Label><select id={`${id}-kind`} value={kind} onChange={e => setKind(e.target.value as 'mcq' | 'short')}><option value="mcq">Trắc nghiệm</option><option value="short">Tự luận ngắn</option></select></div>
        <div className="form-field"><Label htmlFor={`${id}-stem`}>Đề bài</Label><textarea id={`${id}-stem`} required maxLength={5000} value={stem} onChange={e => setStem(e.target.value)} /></div>
        <div className="form-field"><Label htmlFor={`${id}-lesson`}>Bài học (tùy chọn)</Label><select id={`${id}-lesson`} value={lesson} onChange={e => setLesson(e.target.value)}><option value="">Không chọn bài học</option>{lessons.map(l => <option key={l.id} value={l.id}>{l.title}</option>)}</select></div>
        {kind === 'mcq' ? <fieldset><legend>Đáp án đúng</legend>{answer === '' && <p role="status" className="form-error">Chọn lại đáp án đúng trước khi lưu.</p>}{options.map((option, i) => <div className="practice-option" key={i}>
          <input type="radio" name={`${id}-answer`} aria-label={`Đáp án đúng ${i + 1}`} checked={answer === String(i)} onChange={() => setAnswer(String(i))} />
          <div className="form-field"><Label htmlFor={`${id}-option-${i}`}>Phương án {i + 1}</Label><Input id={`${id}-option-${i}`} required maxLength={1000} value={option} onChange={e => setOptions(options.map((v, n) => n === i ? e.target.value : v))} /></div>
          <Button type="button" variant="outline" aria-label={`Bớt phương án ${i + 1}`} disabled={options.length <= 2} onClick={() => { setOptions(options.filter((_, n) => n !== i)); setAnswer(answer === '' || Number(answer) === i ? '' : String(Number(answer) > i ? Number(answer) - 1 : Number(answer))); }}>Bớt</Button>
        </div>)}<Button type="button" variant="outline" disabled={options.length >= 6} onClick={() => setOptions([...options, ''])}>Thêm phương án</Button></fieldset> : <div className="form-field"><Label htmlFor={`${id}-sample`}>Đáp án mẫu</Label><textarea id={`${id}-sample`} required maxLength={5000} value={sample} onChange={e => setSample(e.target.value)} /></div>}
        <div className="form-field"><Label htmlFor={`${id}-explanation`}>Giải thích</Label><textarea id={`${id}-explanation`} maxLength={5000} value={explanation} onChange={e => setExplanation(e.target.value)} /></div>
      </fieldset>
      <PracticeError error={mutation.error} /><Button type="submit" disabled={mutation.isPending || !stem.trim() || (kind === 'mcq' ? !validOptions || answer === '' : !sample.trim())}>{mutation.isPending ? 'Đang lưu…' : 'Lưu câu hỏi'}</Button>
    </form>
  </Dialog>;
}

function QuestionActions({ classId, question, lessons }: { classId: string; question: LecturerQuestion; lessons: Lesson[] }) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (action: 'approve' | 'publish' | 'retire') => apiFetch<LecturerQuestion>(`/practice/${question.id}/${action}`, { method: 'POST' }),
    onError: async error => {
      if (error instanceof ApiError && ['source_changed', 'invalid_transition'].includes(error.code)) {
        await client.invalidateQueries({ queryKey: ['practice', classId] });
      }
    },
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['practice', classId] }); setOpen(false); },
  });
  const stale = question.origin === 'ai' && question.source?.is_current === false;
  const sourceWarning = stale ? 'Học liệu nguồn của câu này đã được thay hoặc thu hồi. Hãy sửa câu hoặc tạo lại.' : undefined;
  if (question.status === 'retired') return null;
  return <div><div className="practice-actions" aria-busy={mutation.isPending}>
    <QuestionDialog classId={classId} lessons={lessons} question={question} />
    {['draft', 'approved'].includes(question.status) && <ConfirmAction label="Xóa câu nháp" name={question.stem} description="Xóa vĩnh viễn câu luyện tập này? Chỉ xóa được khi chưa có lượt làm và chưa có câu thay thế tham chiếu." action={() => apiFetch(`/practice/${question.id}`, { method: 'DELETE' })} queryKeys={[[ 'practice', classId ]]} />}
    {question.origin === 'ai' && question.status === 'draft' && <Button variant="outline" disabled={mutation.isPending || stale} title={sourceWarning} onClick={() => mutation.mutate('approve')}>Duyệt</Button>}
    {((question.origin === 'lecturer' && question.status === 'draft') || question.status === 'approved') && <Button disabled={mutation.isPending || stale} title={sourceWarning} onClick={() => mutation.mutate('publish')}>Công bố</Button>}
    {question.status === 'published' && <Dialog title="Ngừng dùng" description="Ngừng dùng câu luyện tập này?" open={open} onOpenChange={setOpen} pending={mutation.isPending} focusCancel trigger={<Button variant="outline" disabled={mutation.isPending}>Ngừng dùng</Button>}>
      <PracticeError error={mutation.error} /><Button disabled={mutation.isPending} onClick={() => mutation.mutate('retire')}>Xác nhận</Button>
    </Dialog>}
  </div><PracticeError error={mutation.error} /></div>;
}

export function LecturerPractice({ classId, userId, lessons }: { classId: string; userId: string; lessons: Lesson[] }) {
  const query = useQuery({ queryKey: ['practice', classId, userId, 'lecturer'], queryFn: () => apiFetch<LecturerQuestion[]>(`/classes/${classId}/practice?include_retired=true`), retry: false });
  useRefusalWatch();
  const blocking = errorBlocks(query);
  return <section className="practice-page"><div className="admin-heading"><h2 className="section-title" data-page-title="">Luyện tập</h2><div className="practice-actions"><QuestionDialog classId={classId} lessons={lessons} /><GenerateDialog classId={classId} /></div></div>
    <ReportsPanel classId={classId} />
    {query.isError && !blocking && <><PracticeError error={query.error} /><RetryError retry={() => void query.refetch()} /></>}
    {query.isPending ? <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải câu luyện tập…</p> : blocking ? <><PracticeError error={query.error} /><RetryError retry={() => void query.refetch()} /></> : !query.data?.length ? <p className="state-panel">Chưa có câu luyện tập. Chọn “Thêm câu hỏi”.</p> : (['draft', 'published', 'retired'] as const).map(status => <details key={status} open={status !== 'retired'}>
      <summary>{status === 'draft' ? 'Nháp' : status === 'published' ? 'Đang dùng' : 'Ngừng dùng'}</summary>
      {query.data.filter(q => q.status === status || (status === 'draft' && q.status === 'approved')).map(q => <article className="practice-card" key={q.id}>
        <h3 className="row-title practice-preview"><QuestionStem text={q.stem} /></h3><div className="practice-labels"><span>{q.kind === 'mcq' ? 'Trắc nghiệm' : 'Tự luận ngắn'}</span><StatusPill tone={q.origin === 'ai' ? 'ai' : 'neutral'} icon="clipboard">{q.origin === 'ai' ? 'AI đề xuất' : 'GV soạn'}</StatusPill>{q.status === 'approved' && <StatusPill tone="ok" icon="check">Đã duyệt</StatusPill>}</div>
        {q.origin === 'ai' && <>
          {q.source && <p className="practice-source"><SourceLink to={`/doc/${q.source.version_id}?page=${q.source.page_index + 1}`}>Nguồn: {q.source.material_title}, trang {q.source.page_label ?? q.source.page_index + 1}</SourceLink></p>}
          {q.source?.is_current === false && <p className="form-error">Nguồn đã thay đổi</p>}
          {q.status === 'draft' && <p className="metadata">Kiểm tra đề, đáp án và giải thích trước khi duyệt.</p>}
        </>}
        {['draft', 'approved'].includes(q.status) ? <AnswerReview question={q} /> : <details className="practice-review"><summary>Đáp án và giải thích</summary><AnswerReview question={q} /></details>}
        <QuestionActions classId={classId} question={q} lessons={lessons} />
      </article>)}
    </details>)}
  </section>;
}

/** What the lecturer approves: every option with the keyed one marked in words, and the explanation. */
function AnswerReview({ question }: { question: LecturerQuestion }) {
  const key = Number(question.answer_key);
  return <div className="practice-answer-review">
    {question.kind === 'mcq' ? <ol className="practice-review-options">{question.options?.map((option, i) => <li key={i} className={i === key ? 'is-key' : undefined}>
      <span className="option-letter" aria-hidden="true">{String.fromCharCode(65 + i)}</span>
      <span className="practice-option-content"><OptionText text={option} /></span>
      {i === key && <StatusPill tone="ok" icon="check">Đáp án</StatusPill>}
    </li>)}</ol> : <><p><strong>Đáp án mẫu</strong></p><QuestionStem text={question.answer_key} /></>}
    <p><strong>Giải thích</strong></p>{question.explanation.trim() ? <QuestionStem text={question.explanation} /> : <p className="metadata">Chưa có giải thích.</p>}
  </div>;
}



type PendingAttempt = { response: string; idempotency_key: string };
// An attempt whose response never arrived keeps its key across navigation, so a retry after
// coming back replays it instead of recording a second attempt (cleared on logout).
const pendingKey = (userId: string, questionId: string) => `dutlearn:draft:${userId}:practice:${questionId}`;
// An answer still being written (not yet sent) survives navigation too; it has no key.
const answerKey = (userId: string, questionId: string) => `dutlearn:draft:${userId}:practice-answer:${questionId}`;
function readPending(key: string): PendingAttempt | null {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? 'null');
    return value && typeof value === 'object' && typeof (value as PendingAttempt).response === 'string' && typeof (value as PendingAttempt).idempotency_key === 'string' ? value as PendingAttempt : null;
  } catch { return null; }
}

function StudentCard({ question, classId, userId }: { question: StudentQuestion; classId: string; userId: string }) {
  const client = useQueryClient();
  const storageKey = pendingKey(userId, question.id);
  const unsentKey = answerKey(userId, question.id);
  const [restored] = useState(() => readPending(storageKey));
  const [response, setResponse] = useState(() => restored?.response ?? sessionStorage.getItem(unsentKey) ?? '');
  const [count, setCount] = useState(question.my_attempts);
  // The latest attempt's outcome: from the list until this card records a newer one.
  const [lastCorrect, setLastCorrect] = useState<boolean | null | undefined>(undefined);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [locked, setLocked] = useState(restored !== null);
  const submission = useRef<PendingAttempt | null>(restored);
  const [resumed, setResumed] = useState(restored !== null);
  // A replayed attempt may already be counted on the server; take the count from it.
  const replay = useRef(restored !== null);
  const baseline = useRef(question.my_attempts);
  const pending = useRef(false);
  const id = useId();
  // The submit button and "Làm lại" disappear when pressed: move focus to what replaced them
  // (the result, or the first answer field) unless the student already went elsewhere.
  const card = useRef<HTMLElement>(null);
  const resultBox = useRef<HTMLDivElement>(null);
  const refocus = useRef<'result' | 'answer' | null>(null);
  const [focusTick, setFocusTick] = useState(0);
  useEffect(() => {
    const target = refocus.current;
    refocus.current = null;
    const active = document.activeElement;
    if (!target || (active && active !== document.body && !card.current?.contains(active))) return;
    if (target === 'result') resultBox.current?.focus();
    else card.current?.querySelector<HTMLElement>('input:not([disabled]), textarea:not([disabled])')?.focus();
  }, [focusTick]);
  const mutation = useMutation({
    mutationFn: (body: { response: string; idempotency_key: string }) => apiFetch<AttemptResult>(`/practice/${question.id}/attempts`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (data, sent) => {
      // A late success of an older attempt must not drop the key of a newer pending one.
      if (readPending(storageKey)?.idempotency_key === sent.idempotency_key) sessionStorage.removeItem(storageKey);
      setResumed(false); void client.invalidateQueries({ queryKey: ['progress', classId] }); refocus.current = 'result'; setFocusTick(n => n + 1); setResult(data); setLastCorrect(data.is_correct);
      if (replay.current) { replay.current = false; void client.invalidateQueries({ queryKey: ['practice', classId] }); setCount(n => Math.max(n, question.my_attempts)); }
      else setCount(n => Math.max(n, question.my_attempts, baseline.current + 1));
    },
    onSettled: () => { pending.current = false; },
  });
  useEffect(() => {
    if (locked || result) return;
    if (response) sessionStorage.setItem(unsentKey, response); else sessionStorage.removeItem(unsentKey);
  }, [unsentKey, response, locked, result]);
  function submit() {
    if (pending.current || result || !response.trim()) return;
    pending.current = true;
    // From here the pending attempt (answer + key) is what survives navigation.
    sessionStorage.removeItem(unsentKey);
    if (!submission.current) { baseline.current = Math.max(count, question.my_attempts); submission.current = { response, idempotency_key: crypto.randomUUID() }; sessionStorage.setItem(storageKey, JSON.stringify(submission.current)); }
    setLocked(true); mutation.mutate(submission.current);
  }
  function restart() { refocus.current = 'answer'; setFocusTick(n => n + 1); sessionStorage.removeItem(storageKey); sessionStorage.removeItem(unsentKey); setResumed(false); replay.current = false; submission.current = null; setResponse(''); setResult(null); setLocked(false); mutation.reset(); }
  const last = lastCorrect !== undefined ? lastCorrect : question.my_last_correct;
  return <article className="practice-card" ref={card}>
    <div className="practice-labels"><StatusPill tone="sky" icon="clipboard">{question.kind === 'mcq' ? 'Trắc nghiệm' : 'Tự luận ngắn'}</StatusPill><p className="metadata" aria-live="polite">Đã làm {Math.max(count, question.my_attempts)} lần</p>{!result && Math.max(count, question.my_attempts) > 0 && last != null && <StatusPill tone={last ? 'ok' : 'bad'} icon={last ? 'check' : 'close'}>{last ? 'Lần gần nhất: Đúng' : 'Lần gần nhất: Chưa đúng'}</StatusPill>}</div>{question.kind === 'short' && <div className="practice-prompt"><QuestionStem text={question.stem} /></div>}
    <form onSubmit={e => { e.preventDefault(); submit(); }}>
      {question.kind === 'mcq' ? <fieldset disabled={locked || mutation.isPending}><legend><QuestionStem text={question.stem} /></legend>{question.options?.map((option, i) => <label className="practice-radio" key={i}><input type="radio" name={id} checked={response === String(i)} onChange={() => setResponse(String(i))} /><span className="option-letter" aria-hidden="true">{String.fromCharCode(65 + i)}</span><span className="practice-option-content"><OptionText text={option} /></span></label>)}</fieldset> : <div className="form-field"><Label htmlFor={id}>Câu trả lời</Label><textarea id={id} required maxLength={5000} disabled={locked || mutation.isPending} value={response} onChange={e => setResponse(e.target.value)} /></div>}
      {!result && <Button type="submit" disabled={mutation.isPending || !response.trim()}>{mutation.isPending ? 'Đang nộp…' : 'Nộp'}</Button>}
    </form>
    {resumed && !mutation.isPending && !mutation.isError && <p role="status" className="metadata">Lần nộp trước chưa nhận được kết quả. Bấm “Nộp” để gửi lại đúng câu trả lời này (không tính thêm lượt), hoặc “Làm lại”.</p>}
    <PracticeError error={mutation.error} />
    {result && <div ref={resultBox} tabIndex={-1} className={`practice-result result-${result.is_correct === null ? 'neutral' : result.is_correct ? 'ok' : 'bad'}`} role="region" aria-label="Kết quả lượt làm">
      <p className={`row-title${result.is_correct === null ? '' : result.is_correct ? ' practice-correct' : ' practice-incorrect'}`}>{result.is_correct === null ? 'Đã ghi nhận câu trả lời' : <><Icon name={result.is_correct ? 'check' : 'close'} />{result.is_correct ? 'Đúng' : 'Chưa đúng'}</>}</p>
      <p><strong>{question.kind === 'mcq' ? 'Đáp án đúng' : 'Đáp án mẫu'}</strong></p><QuestionStem text={question.kind === 'mcq' ? question.options?.[Number(result.answer_key)] ?? result.answer_key : result.answer_key} />
      <p><strong>Giải thích</strong></p><QuestionStem text={result.explanation} />
      {/* A new tab keeps this result on screen while the student reads the passage. */}
      {result.source && <p className="practice-source"><SourceLink to={`/doc/${result.source.version_id}?page=${result.source.page_index + 1}&hl=${result.source.char_start}-${result.source.char_end}`}>Xem đoạn nguồn: {result.source.material_title}, trang {result.source.page_label ?? result.source.page_index + 1}</SourceLink></p>}
      {question.kind === 'short' && <p>Câu tự luận không chấm tự động; hãy tự đối chiếu với đáp án mẫu.</p>}
    </div>}
    {(result || mutation.isError || resumed) && <Button variant="outline" disabled={mutation.isPending} onClick={restart}>Làm lại</Button>}
  </article>;
}

type Filter = 'all' | 'new' | 'wrong' | 'due';
const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'Tất cả' }, { value: 'new', label: 'Chưa làm' }, { value: 'wrong', label: 'Sai lần gần nhất' }, { value: 'due', label: 'Cần ôn hôm nay' },
];
const isDue = (q: StudentQuestion, now: number) => !!q.review_due_at && Date.parse(q.review_due_at) <= now;
function matches(q: StudentQuestion, filter: Filter, now: number) {
  return filter === 'all' || (filter === 'new' && q.my_attempts === 0) || (filter === 'wrong' && q.my_last_correct === false) || (filter === 'due' && isDue(q, now));
}

export function StudentPractice({ classId, userId, lessons = [] }: { classId: string; userId: string; lessons?: Lesson[] }) {
  const query = useQuery({ queryKey: ['practice', classId, userId, 'student'], queryFn: () => apiFetch<StudentQuestion[]>(`/classes/${classId}/practice`), retry: false });
  useRefusalWatch();
  const blocking = errorBlocks(query);
  const [session, setSessionState] = useState<SessionState | null>(() => readSession(userId, classId));
  const [lesson, setLesson] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const id = useId();
  function setSession(next: SessionState | null) { saveSession(userId, classId, next); setSessionState(next); }
  const all = Array.isArray(query.data) ? query.data : [];
  const now = Date.now();
  const inLesson = all.filter(q => !lesson || q.lesson_id === lesson);
  const shown = inLesson.filter(q => matches(q, filter, now));
  const due = all.filter(q => isDue(q, now));
  const usedLessons = lessons.filter(l => all.some(q => q.lesson_id === l.id));
  const byId = new Map(all.map(q => [q.id, q]));
  function start() { const ids = pickQuestions(shown.length ? shown : inLesson); if (ids.length) setSession(newSession(ids, 'Phiên luyện tập')); }
  return <section className="practice-page"><h2 className="section-title" data-page-title="">Luyện tập</h2>
    {query.isError && !blocking && <><PracticeError error={query.error} /><RetryError retry={() => void query.refetch()} /></>}
    {query.isPending ? <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải câu luyện tập…</p> : blocking ? <><PracticeError error={query.error} /><RetryError retry={() => void query.refetch()} /></> : session ? <PracticeSession state={session} questions={byId} onChange={setSession} onExit={() => setSession(null)} onNew={() => { const ids = pickQuestions(inLesson); setSession(ids.length ? newSession(ids, 'Phiên luyện tập') : null); }} /> : all.length ? <>
      <div className="practice-toolbar">
        <div className="practice-actions">
          <Button onClick={start} disabled={!inLesson.length}>Bắt đầu phiên ({Math.min(SESSION_SIZE, (shown.length ? shown : inLesson).length)} câu)</Button>
          <Button variant="outline" disabled={!due.length} onClick={() => setSession(newSession(due.slice(0, 10).map(q => q.id), 'Ôn câu sai'))}>Ôn câu sai ({due.length})</Button>
        </div>
        <div className="practice-filters">
          {usedLessons.length > 0 && <div className="form-field"><Label htmlFor={`${id}-lesson`}>Chương</Label><select id={`${id}-lesson`} value={lesson} onChange={e => setLesson(e.target.value)}><option value="">Tất cả chương</option>{usedLessons.map(l => <option key={l.id} value={l.id}>{l.title}</option>)}</select></div>}
          <div className="practice-chips" role="group" aria-label="Lọc câu hỏi">{FILTERS.map(f => <button type="button" key={f.value} className="chip" aria-pressed={filter === f.value} onClick={() => setFilter(f.value)}>{f.label} ({inLesson.filter(q => matches(q, f.value, now)).length})</button>)}</div>
        </div>
      </div>
      {shown.length ? shown.map(q => <StudentCard key={q.id} question={q} classId={classId} userId={userId} />) : <p className="state-panel">Không có câu nào khớp bộ lọc.</p>}
    </> : <p className="state-panel">Giảng viên chưa công bố câu luyện tập nào.</p>}
  </section>;
}

const REASON_LABEL: Record<PracticeReport['reason'], string> = { wrong_key: 'Đáp án sai', unclear: 'Đề không rõ', off_topic: 'Không đúng nội dung', other: 'Lý do khác' };

function ReportsPanel({ classId }: { classId: string }) {
  const client = useQueryClient();
  const summary = useRef<HTMLElement>(null);
  const query = useQuery({ queryKey: ['practice', classId, 'reports'], queryFn: () => apiFetch<PracticeReport[]>(`/classes/${classId}/practice/reports`), retry: false });
  const resolve = useMutation({
    mutationFn: (reportId: string) => apiFetch<PracticeReport>(`/practice-reports/${reportId}/resolve`, { method: 'POST' }),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: ['practice', classId, 'reports'] }); summary.current?.focus(); },
  });
  const reports = Array.isArray(query.data) ? query.data : [];
  return <details className="practice-reports" open={reports.length > 0}>
    <summary ref={summary}>Báo lỗi từ sinh viên ({reports.length})</summary>
    {query.isError && <PracticeError error={query.error} />}
    {!query.isPending && !reports.length && <p className="metadata">Không có báo lỗi chưa xử lý.</p>}
    <ul>{reports.map(r => <li key={r.id} className="practice-card">
      <div className="practice-labels"><StatusPill tone="bad" icon="flag">{REASON_LABEL[r.reason]}</StatusPill><span className="metadata">{r.student_name} · {formatDateTime(r.created_at)}</span></div>
      <div className="practice-preview"><QuestionStem text={r.stem} /></div>
      {r.note && <p>“{r.note}”</p>}
      <p className="metadata">Sửa câu bằng nút “Sửa” trong danh sách bên dưới; câu mới thay câu cũ, các lần làm cũ giữ nguyên.</p>
      <Button variant="outline" disabled={resolve.isPending} onClick={() => resolve.mutate(r.id)}>Đánh dấu đã xử lý</Button>
    </li>)}</ul>
    <PracticeError error={resolve.error} />
  </details>;
}
