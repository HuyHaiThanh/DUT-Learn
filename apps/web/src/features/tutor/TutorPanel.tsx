import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError, apiFetch } from '@/api/client';
import { isUnauthorized } from '@/features/auth';
import { LoginRedirect } from '@/components/feedback';
import { sendEvent } from '@/features/events';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Icon } from '@/components/icons';
import { AnswerActions, quickQuestions } from './AnswerActions';
import { findInMaterial } from '@/features/reader/api';
import { AnswerText, CitationButton, numberByAppearance, readableExcerpt } from './AnswerText';
import type { Answer, Citation, Context, Message } from './api';
import './tutor.css';

type Question = { question: string; mode: 'answer' | 'hint'; page_index: number; focus?: 'page' };
function resizeQuestionInput(input: HTMLTextAreaElement) {
  const style = getComputedStyle(input);
  const lineHeight = parseFloat(style.lineHeight) || 21;
  const padding = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
  const border = (parseFloat(style.borderTopWidth) || 0) + (parseFloat(style.borderBottomWidth) || 0);
  const minHeight = lineHeight * 2 + padding + border;
  const maxHeight = lineHeight * 6 + padding + border;
  input.style.height = 'auto';
  input.style.height = `${Math.min(maxHeight, Math.max(minHeight, input.scrollHeight + border))}px`;
  input.style.overflowY = input.scrollHeight + border > maxHeight ? 'auto' : 'hidden';
}
function errorText(error: unknown) {
  if (!(error instanceof ApiError)) return 'Không kết nối được máy chủ.';
  if (error.status === 503 && error.code === 'embedding_unavailable') return 'Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau.';
  if (error.status === 503 && error.code === 'reranker_unavailable') return 'Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau.';
  return ({ 404: 'Học liệu hoặc lớp này không còn hiệu lực với bạn (có thể vừa bị thu hồi). Hãy quay lại trang lớp.', 409: 'Học liệu vừa được thay đổi, hãy hỏi lại.', 429: 'Trợ giảng đang bận, vui lòng thử lại sau ít phút.', 503: 'Trợ giảng tạm thời không sẵn sàng.', 504: 'Trợ giảng phản hồi quá lâu, hãy thử lại.' } as Record<number, string>)[error.status] ?? 'Không thể gửi câu hỏi. Hãy thử lại.';
}

/** Keywords of a question for the find box: drop short filler words. */
export function searchTerms(question: string) {
  const stop = new Set(['là', 'gì', 'thế', 'nào', 'của', 'và', 'có', 'không', 'cho', 'em', 'tôi', 'mình', 'hỏi', 'về', 'trong', 'như', 'được', 'các', 'một', 'những', 'hãy', 'giải', 'thích']);
  const words = question.toLowerCase().replace(/[?!.,;:«»“”"()]/g, ' ').split(/\s+/).filter(w => w.length > 1 && !stop.has(w));
  return words.slice(0, 6).join(' ') || question.trim().slice(0, 60);
}

/** "trang này", "đoạn code này": the student points at the open page, so ask about that page. */
export function asksAboutPage(question: string) {
  return /(?:trang|đoạn|mã|code|tệp|file|chương trình|hàm|ví dụ)\s+(?:mã |code |nguồn |trên )*này(?![\p{L}\p{N}])/iu.test(question.normalize('NFC'));
}

/** Greetings and thanks need no sources; answer them here instead of "chưa đủ căn cứ". */
export function smallTalk(question: string) {
  const text = question.normalize('NFC').trim().toLowerCase().replace(/[!.~\s]+$/u, '');
  if (/^(?:(?:em |mình )?(?:xin )?(?:chào|chao)|hello|hi|hey|alo)(?: (?:bạn|ban|em|ad|thầy|cô|trợ giảng|mọi người|nhé|ạ))*$/u.test(text)) return 'Chào bạn! Mình trả lời câu hỏi về bài học, dựa trên học liệu giảng viên đã công bố và có dẫn nguồn. Bạn thử hỏi một khái niệm trong bài, hoặc chọn một gợi ý bên dưới.';
  if (/^(?:(?:em |mình )?(?:cảm ơn|cám ơn|cam on)|thanks|thank you|tks)(?: (?:bạn|ban|em|nhiều|nhé|ạ|thầy|cô|trợ giảng))*$/u.test(text)) return 'Không có gì. Nếu còn chỗ nào chưa rõ, bạn cứ hỏi tiếp nhé.';
  return null;
}

export function TutorPanel({ context, pageIndex, readingMode = 'pdf', readingMaterialId, userId, versionId, canAskLecturer = false }: { context: Context; pageIndex: number; readingMode?: 'pdf' | 'text'; readingMaterialId?: string; userId?: string; versionId?: string; canAskLecturer?: boolean }) {
  const navigate = useNavigate();
  const location = useLocation();
  const id = useId();
  // The question being typed survives the panel unmounting (a failed context refetch hides it).
  const draftKey = userId ? `dutlearn:draft:${userId}:tutor:${context.material_id}` : null;
  const [question, setQuestion] = useState(() => (draftKey && sessionStorage.getItem(draftKey)) || '');
  useEffect(() => { if (!draftKey) return; if (question) sessionStorage.setItem(draftKey, question); else sessionStorage.removeItem(draftKey); }, [draftKey, question]);
  // UX3: "Hỏi trợ giảng" on a selected passage prefills the question.
  useEffect(() => {
    function ask(e: Event) {
      const text = (e as CustomEvent<string>).detail;
      if (typeof text !== 'string') return;
      setQuestion(text.slice(0, 2000));
      requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('.tutor-panel textarea')?.focus({ preventScroll: true }));
    }
    window.addEventListener('dutlearn:ask', ask);
    return () => window.removeEventListener('dutlearn:ask', ask);
  }, []);
  const [mode, setMode] = useState<'answer' | 'hint'>('answer');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [history, setHistory] = useState<'loading' | 'ready' | 'error'>('loading');
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const [pending, setPending] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [failure, setFailure] = useState<{ text: string; request: Question } | null>(null);
  const [notice, setNotice] = useState('');
  const [unauthorized, setUnauthorized] = useState(false);
  const request = useRef<AbortController | null>(null);
  const historyRequest = useRef<AbortController | null>(null);
  const sourceRequest = useRef<AbortController | null>(null);
  const messageList = useRef<HTMLDivElement | null>(null);
  const scrollSpace = useRef<HTMLDivElement | null>(null);
  const questionInput = useRef<HTMLTextAreaElement | null>(null);
  const historyLoading = useRef(true);
  const generation = useRef(0);
  const length = Array.from(question).length;

  useLayoutEffect(() => {
    const list = messageList.current;
    const space = scrollSpace.current;
    if (!list || !space) return;
    const last = messages.at(-1);
    const answer = last?.role === 'assistant' ? list.querySelector<HTMLElement>('[data-last-answer="true"]') : null;
    function scroll() {
      if (!list || !space) return;
      space.style.height = '0px';
      if (answer && !pending) {
        const style = getComputedStyle(list);
        const top = parseFloat(style.paddingTop) || 0;
        const bottom = parseFloat(style.paddingBottom) || 0;
        space.style.height = `${Math.max(0, list.clientHeight - top - bottom - answer.getBoundingClientRect().height)}px`;
        list.scrollTop += answer.getBoundingClientRect().top - list.getBoundingClientRect().top - top;
      } else if (messages.length) list.scrollTop = list.scrollHeight;
    }
    scroll();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(scroll);
    observer.observe(list);
    if (answer) observer.observe(answer);
    return () => observer.disconnect();
  }, [messages, pending]);

  useLayoutEffect(() => { if (questionInput.current) resizeQuestionInput(questionInput.current); }, [question]);
  useEffect(() => {
    const resize = () => { if (questionInput.current) resizeQuestionInput(questionInput.current); };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    historyRequest.current = controller;
    historyLoading.current = true;
    async function load() {
      try {
        const sessions = await apiFetch<{ id: string; material_id: string | null; created_at: string }[]>(`/tutor/sessions?class_id=${context.class_id}`, { signal: controller.signal, cache: 'no-store' });
        if (controller.signal.aborted) return;
        const session = sessions.filter(s => s.material_id === context.material_id).sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
        const rows = session ? await apiFetch<Message[]>(`/tutor/sessions/${session.id}/messages`, { signal: controller.signal, cache: 'no-store' }) : [];
        if (!controller.signal.aborted) { setSessionId(session?.id ?? null); setMessages(rows); setHistory('ready'); historyLoading.current = false; }
      } catch (error) {
        if (!controller.signal.aborted) { setUnauthorized(isUnauthorized(error)); setHistory('error'); historyLoading.current = false; }
      }
    }
    void load();
    return () => { controller.abort(); request.current?.abort(); sourceRequest.current?.abort(); };
    // versionId: the panel stays mounted when the reader moves to a newer version of the
    // same material; reload so answers whose sources were superseded show as withdrawn.
  }, [context.class_id, context.material_id, versionId, historyAttempt]);

  useEffect(() => {
    if (!pending) return;
    const start = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [pending]);

  function refreshWithdrawn() {
    request.current?.abort(); request.current = null; setPending(false);
    historyRequest.current?.abort(); historyLoading.current = true;
    // Hide all answers conservatively: uncited prompt sources are not in the DTO.
    setMessages(rows => rows.map(message => message.role === 'assistant'
      ? { ...message, content: null, citations: [], limitation: null, status: 'source_withdrawn' }
      : message));
    setHistory('loading');
    setHistoryAttempt(n => n + 1);
  }

  async function send(payload: Question, retry = false) {
    if (request.current || historyLoading.current || history !== 'ready' || !payload.question.trim() || Array.from(payload.question).length > 2000) return;
    const reply = smallTalk(payload.question);
    if (reply) {
      const at = crypto.randomUUID();
      setMessages(rows => [...rows, { id: `local-${at}-q`, role: 'user', mode: payload.mode, content: payload.question, status: 'ok', citations: [] }, { id: `local-${at}`, role: 'assistant', content: reply, status: 'ok', citations: [] }]);
      setQuestion(''); setFailure(null); setNotice('Trợ giảng đã trả lời.');
      return;
    }
    if (!payload.focus && asksAboutPage(payload.question)) payload = { ...payload, focus: 'page' };
    const controller = new AbortController();
    request.current = controller;
    // Like any chat box: the text leaves the box when sent, and comes back only if sending failed.
    setQuestion(current => current === payload.question ? '' : current);
    const giveBack = () => { if (!retry && !payload.focus) setQuestion(current => current || payload.question); };
    setPending(true); setSeconds(0); setFailure(null); setNotice('');
    if (!retry) setMessages(rows => [...rows, { id: crypto.randomUUID(), role: 'user', mode: payload.mode, content: payload.question, status: 'ok', citations: [], focus: payload.focus }]);
    try {
      const result = await apiFetch<Answer>('/tutor/ask', { method: 'POST', signal: controller.signal, body: JSON.stringify({ class_id: context.class_id, material_id: context.material_id, ...payload, session_id: sessionId }) });
      if (controller.signal.aborted) return;
      setSessionId(result.session_id);
      setMessages(rows => [...rows, { id: result.message_id, role: 'assistant', mode: payload.mode, content: result.answer, status: result.status, citations: result.citations, limitation: result.limitation, model: result.model, understood_as: result.understood_as }]);
      setNotice('Trợ giảng đã trả lời.');
    } catch (error) {
      if (!controller.signal.aborted) {
        giveBack();
        setUnauthorized(isUnauthorized(error)); setFailure({ text: errorText(error), request: payload });
        if (error instanceof ApiError && [404, 409].includes(error.status)) refreshWithdrawn();
      }
    } finally {
      if (request.current === controller) { request.current = null; setPending(false); }
    }
  }

  async function open(citation: Citation) {
    sourceRequest.current?.abort();
    const controller = new AbortController(); sourceRequest.current = controller;
    const currentGeneration = generation.current;
    setNotice('Đang mở nguồn…');
    try {
      const source = await apiFetch<{ version_id: string; page_index: number; char_start: number; char_end: number }>(`/citations/${citation.id}/open`, { signal: controller.signal, cache: 'no-store' });
      if (!controller.signal.aborted && currentGeneration === generation.current) {
        void sendEvent(context.class_id, 'citation_opened', citation.id); setNotice('');
        const previous = (location.state as { source?: { returnTo: string; returnMode: 'pdf' | 'text'; tutorVersionId?: string; returnMaterialId?: string } } | null)?.source;
        navigate(`/doc/${source.version_id}?page=${source.page_index + 1}&hl=${source.char_start}-${source.char_end}`, { state: { source: { ordinal: citation.label ?? citation.ordinal, returnTo: previous?.returnTo ?? location.pathname + location.search, returnMode: previous?.returnMode ?? readingMode, returnMaterialId: previous ? previous.returnMaterialId : readingMaterialId, tutorPageIndex: pageIndex, tutorVersionId: previous?.tutorVersionId ?? (location.state as { tutorVersionId?: string } | null)?.tutorVersionId ?? location.pathname.split('/').at(-1) } } });
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.status === 410) refreshWithdrawn();
        setUnauthorized(isUnauthorized(error)); setNotice(error instanceof ApiError && error.status === 410 ? 'Nguồn này đã bị thu hồi hoặc thay thế.' : 'Không kết nối được máy chủ.'); }
    }
  }

  function newSession() {
    generation.current++; historyRequest.current?.abort(); sourceRequest.current?.abort();
    historyLoading.current = false; setHistory('ready'); setSessionId(null); setMessages([]); setFailure(null); setNotice('Đã bắt đầu cuộc hỏi đáp mới.');
    // A refused question stays in the box for rewording; a new conversation starts clean, unsent drafts stay.
    setQuestion(current => messages.some(m => m.role === 'user' && m.content === current) ? '' : current);
  }
  if (unauthorized) return <LoginRedirect />;
  const quick = <div className="tutor-quick" role="group" aria-label="Hỏi nhanh về trang đang đọc">{quickQuestions(context.material_title, String(pageIndex + 1)).map(item => <button key={item.label} type="button" disabled={pending} onClick={() => void send({ question: item.question, mode, page_index: pageIndex, focus: 'page' })}>{item.label}</button>)}</div>;
  return <section className={`tutor-panel${messages.length ? ' has-messages' : ''}`} aria-labelledby={`${id}-title`}>
    <header><div className="tutor-heading"><h2 id={`${id}-title`}><Icon name="message" />Trợ giảng</h2><div className="tutor-history-actions"><Button variant="ghost" aria-label="Lịch sử hỏi đáp" disabled={pending} onClick={() => { setHistory('loading'); setHistoryAttempt(n => n + 1); }}><Icon name="history" /></Button><Button variant="ghost" disabled={pending} onClick={newSession}>Cuộc hỏi đáp mới</Button></div></div>
      <p className="tutor-scope"><Icon name="shield" />Chỉ dùng học liệu đã công bố{context.class_code ? ` của ${context.class_code}` : ' của lớp'}</p>
      <div className="tutor-modes" role="group" aria-label="Chế độ trả lời">{(['answer', 'hint'] as const).map(value => <Button key={value} variant={mode === value ? 'default' : 'outline'} aria-pressed={mode === value} onClick={() => setMode(value)}>{value === 'answer' ? 'Trả lời' : 'Dẫn dắt từng bước'}</Button>)}</div><p className="tutor-mode-note">{mode === 'answer' ? 'Trả lời trực tiếp, kèm nguồn trong học liệu.' : 'Gợi mở từng bước để bạn tự tìm ra, không đưa đáp án ngay.'}</p>
    </header>
    <div ref={messageList} className="tutor-messages" aria-label="Luồng hỏi đáp">
      {history === 'loading' && <p role="status" className="state-panel loading-state"><span className="spinner" aria-hidden="true" />Đang tải lịch sử…</p>}
      {history === 'error' && <div role="alert">Không tải được lịch sử. <Button variant="outline" onClick={() => { setHistory('loading'); setHistoryAttempt(n => n + 1); }}>Thử lại lịch sử</Button></div>}
      {history === 'ready' && messages.length === 0 && <div className="tutor-welcome"><p className="tutor-welcome-line">Mình chỉ trả lời từ học liệu của lớp và luôn dẫn nguồn.</p>
        {quick}</div>}
      {messages.map((message, index) => { const cited = numberByAppearance(message.content ?? '', message.citations); return <article key={message.id} data-last-answer={message.role === 'assistant' && index === messages.length - 1 ? 'true' : undefined} className={`tutor-message ${message.role === 'user' ? 'tutor-question' : ''}`}>
        <p className="metadata">{message.role === 'user' ? message.mode ? message.mode === 'hint' ? 'Dẫn dắt' : 'Trả lời' : 'Bạn' : message.mode === 'hint' ? 'Trợ giảng · Gợi ý' : 'Trợ giảng'}</p>
        {message.status === 'source_withdrawn' ? <p className="tutor-neutral"><Icon name="alert" />{message.notice ?? 'Nguồn này đã bị thu hồi hoặc thay thế.'}</p> : <>
          <div className={message.status === 'insufficient_evidence' ? 'tutor-neutral' : undefined}>{message.status === 'insufficient_evidence' && <strong><Icon name="alert" />Học liệu chưa đủ căn cứ</strong>}<AnswerText text={message.content ?? message.notice ?? ''} citations={cited} open={open} />{message.status === 'insufficient_evidence' && messages[index - 1]?.role === 'user' && <div className="tutor-next"><button type="button" onClick={() => findInMaterial(searchTerms(messages[index - 1].content ?? ''))}><Icon name="search" />Tìm trong học liệu</button>{index === messages.length - 1 && messages[index - 1].focus !== 'page' && <button type="button" disabled={pending} onClick={() => void send({ question: messages[index - 1].content ?? '', mode, page_index: pageIndex, focus: 'page' })}><Icon name="book" />Hỏi theo trang đang đọc</button>}</div>}</div>
          {message.understood_as && <p className="tutor-model">Đã hiểu là: “{message.understood_as}”</p>}
          {message.role === 'assistant' && ['ok', 'insufficient_evidence'].includes(message.status) && message.model && <p className="tutor-model">Mô hình: {message.model}</p>}
          {message.limitation && <p className="tutor-neutral"><Icon name="alert" />{message.limitation}</p>}
          {cited.length > 0 && <ol className="tutor-sources" aria-label="Nguồn trích dẫn">{cited.map(citation => <li key={citation.id}><CitationButton citation={citation} open={open} /> <span>{citation.material_title} · tr. {citation.page_label ?? citation.page_index + 1}</span><p>{readableExcerpt(citation.excerpt)}</p><button className="source-open-button" onClick={() => void open(citation)}>Mở đoạn này</button></li>)}</ol>}
          {message.role === 'assistant' && ['ok', 'insufficient_evidence'].includes(message.status) && !message.id.startsWith('local-') && <AnswerActions message={message} cited={cited} versionId={versionId} pageIndex={pageIndex} question={canAskLecturer && messages[index - 1]?.role === 'user' ? messages[index - 1].content ?? '' : undefined} />}
        </>}
      </article>; })}
      {pending && <div className="tutor-waiting"><span className="spinner" aria-hidden="true" /><strong>Đang tìm trong học liệu và soạn câu trả lời…</strong><p className="tutor-step">{seconds < 4 ? 'Bước 1/2: đang tìm đoạn liên quan trong học liệu' : 'Bước 2/2: đang soạn câu trả lời'}</p><p>Đã chờ {seconds} giây</p><Button variant="outline" onClick={() => { request.current?.abort(); request.current = null; setPending(false); setQuestion(current => current || (messages.at(-1)?.role === 'user' && !messages.at(-1)?.focus ? messages.at(-1)?.content ?? '' : '')); setNotice('Đã hủy chờ kết quả.'); }}>Hủy chờ</Button></div>}
      <div ref={scrollSpace} className="tutor-scroll-space" aria-hidden="true" />
    </div>
    <div className={pending || notice === 'Trợ giảng đã trả lời.' ? 'sr-only' : 'tutor-status'} aria-live="polite" aria-atomic="true">{pending ? 'Đang tìm trong học liệu và soạn câu trả lời…' : notice}</div>
    {failure && <div role="alert" className="tutor-error"><strong><Icon name="alert" />Chưa thể trả lời</strong><p>{failure.text}</p><p>Giữ câu hỏi này và thử gửi lại.</p><Button variant="outline" disabled={pending} onClick={() => void send(failure.request, true)}>Thử lại</Button></div>}
    {messages.length > 0 && quick}
    <form onSubmit={e => { e.preventDefault(); void send({ question, mode, page_index: pageIndex }); }}>
      <Label className="sr-only" htmlFor={`${id}-question`}>Câu hỏi cho trợ giảng</Label>
      <textarea ref={questionInput} id={`${id}-question`} rows={2} value={question} aria-describedby={`${id}-hint ${id}-count`} aria-invalid={length > 2000} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send({ question, mode, page_index: pageIndex }); } }} />
      <div className="tutor-submit"><p className="tutor-composer-hint"><span id={`${id}-count`} className={length > 2000 ? 'form-error' : undefined}>{length}/2000</span> · <span id={`${id}-hint`}><span className="tutor-hint-key">Enter để gửi, Shift+Enter để xuống dòng · </span>Mỗi câu được trả lời độc lập</span></p><Button type="submit" disabled={pending || history !== 'ready' || !question.trim() || length > 2000}>Hỏi</Button></div>
    </form>
    <p className="tutor-caution">Trợ giảng có thể sai. Hãy đối chiếu nguồn.</p>
  </section>;
}
