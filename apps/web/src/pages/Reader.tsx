import { useEffect, useRef, useState, type ReactNode, type WheelEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ApiError, apiFetch, noteRefusal } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import { homePath, isUnauthorized, useMe } from '@/features/auth';
import { LoginRedirect } from '@/components/feedback';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TutorPanel } from '@/features/tutor/TutorPanel';
import { readerContext } from '@/features/tutor/api';
import { useReadingPosition } from '@/features/tutor/ReadingProgress';
import { sendEvent } from '@/features/events';
import { reflowPageText } from '@/features/tutor/pageText';
import { OutlineMenu } from '@/features/outline';
import { CodeBlock, fenceLanguage } from '@/components/CodeBlock';
import { BookmarkButton, DocSearch, NotesPanel, SelectionMenu, SidePanel } from '@/features/reader/ReaderTools';
import { AskLecturerDialog } from '@/features/questions/AskLecturer';
import { askLecturer } from '@/features/questions/api';
import { ChapterNav } from '@/features/reader/ChapterNav';
import './reader.css';

type PageText = { page_index: number; page_label: string; text: string; chunks: { id: string; ordinal: number; kind: string; char_start: number; char_end: number }[] };
type ReaderPage = PageText & { count: number; kind: string };

async function loadPage(versionId: string, page: number, signal: AbortSignal): Promise<ReaderPage> {
  const response = await fetch(`/api/material-versions/${versionId}/pages/${page - 1}/text`, { credentials: 'include', cache: 'no-store', signal });
  if (!response.ok) { noteRefusal(response.status); throw new ApiError(response.status, 'read_failed', 'Không thể tải trang học liệu.'); }
  return { ...await response.json() as PageText, count: Number(response.headers.get('X-Page-Count')), kind: response.headers.get('X-Material-Kind') ?? 'text' };
}

// RV87: a source file or notebook page (only code chunks) is shown as code, lines kept.
export function isCodePage(page: PageText) {
  return page.chunks.length > 0 && page.chunks.every(chunk => chunk.kind === 'code');
}

// The stored text wraps the code in a Markdown fence; show the code only, keeping the
// highlight (code point offsets into the stored text) on the same characters.
export function codeView(text: string, highlight: string | null) {
  const chars = Array.from(text);
  const lines = text.split('\n');
  const fence = /^\s*```[\w+#.-]*\s*$/;
  const skip = lines.length > 1 && fence.test(lines[0]) ? Array.from(lines[0]).length + 1 : 0;
  let end = chars.length;
  let tail = text.replace(/\s+$/, '');
  if (skip && tail.endsWith('```') && fence.test(tail.split('\n').pop() ?? '')) {
    tail = tail.slice(0, tail.lastIndexOf('```'));
    end = Array.from(tail.replace(/\n$/, '')).length;
  }
  const shown = chars.slice(skip, Math.max(skip, end)).join('');
  const match = /^(\d+)-(\d+)$/.exec(highlight ?? '');
  if (!match) return { text: shown, highlight };
  const length = Array.from(shown).length;
  const start = Math.min(length, Math.max(0, Number(match[1]) - skip));
  const stop = Math.min(length, Math.max(0, Number(match[2]) - skip));
  return { text: shown, highlight: stop > start ? `${start}-${stop}` : null };
}

export function HighlightedText({ text, highlight }: { text: string; highlight: string | null }) {
  const match = /^(\d+)-(\d+)$/.exec(highlight ?? '');
  const chars = Array.from(text); // Python offsets count Unicode code points, not UTF-16 units.
  const start = match ? Number(match[1]) : -1;
  const end = match ? Number(match[2]) : -1;
  if (start < 0 || end <= start || end > chars.length) return <>{text}</>;
  return <>{chars.slice(0, start).join('')}<mark>{chars.slice(start, end).join('')}</mark>{chars.slice(end).join('')}</>;
}

function PdfPage({ versionId, page, zoom, onError }: { versionId: string; page: number; zoom: number; onError: (error: Error) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(entries => setWidth(Math.max(100, entries[0].contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const [document, setDocument] = useState<{ versionId: string; pdf: import('pdfjs-dist').PDFDocumentProxy } | null>(null);
  const errorHandler = useRef(onError);
  errorHandler.current = onError;
  useEffect(() => {
    const controller = new AbortController();
    let disposed = false;
    let task: import('pdfjs-dist').PDFDocumentLoadingTask | undefined;
    async function load() {
      setLoading(true);
      try {
        const pdfjs = await import('pdfjs-dist');
        const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
        if (disposed) return;
        pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
        const response = await fetch(`/api/material-versions/${versionId}/file`, { credentials: 'include', cache: 'no-store', signal: controller.signal });
        if (!response.ok) { noteRefusal(response.status); throw new ApiError(response.status, 'read_failed', 'Không thể tải PDF.'); }
        const bytes = new Uint8Array(await response.arrayBuffer());
        if (disposed) return;
        task = pdfjs.getDocument({ data: bytes });
        const pdf = await task.promise;
        if (!disposed) setDocument({ versionId, pdf });
      } catch (error) { if (!disposed) errorHandler.current(error instanceof Error ? error : new Error('Không thể hiển thị PDF.')); }
    }
    void load();
    return () => {
      disposed = true; controller.abort();
      // pdf.js 6 releases the document and worker through its loading task.
      void task?.destroy();
    };
  }, [versionId]);
  useEffect(() => {
    if (!document || document.versionId !== versionId) return;
    let disposed = false;
    let render: import('pdfjs-dist').RenderTask | undefined;
    async function draw() {
      setLoading(true);
      try {
        const pdfPage = await document!.pdf.getPage(page);
        if (disposed || !canvas.current) return;
        const base = pdfPage.getViewport({ scale: 1 });
        const viewport = pdfPage.getViewport({ scale: width / base.width * zoom });
        const pixelRatio = window.devicePixelRatio || 1;
        canvas.current.width = viewport.width * pixelRatio;
        canvas.current.height = viewport.height * pixelRatio;
        canvas.current.style.width = `${viewport.width}px`;
        canvas.current.style.height = `${viewport.height}px`;
        render = pdfPage.render({ canvas: canvas.current, viewport, transform: pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0] });
        await render.promise;
        if (!disposed) setLoading(false);
      } catch (error) { if (!disposed) errorHandler.current(error instanceof Error ? error : new Error('Không thể hiển thị PDF.')); }
    }
    void draw();
    return () => { disposed = true; render?.cancel(); };
  }, [document, versionId, page, zoom, width]);
  return <div ref={container} className="pdf-viewport" aria-busy={loading}>{loading && <p className="loading-state" role="status"><span className="spinner" aria-hidden="true" />Đang vẽ trang PDF…</p>}<canvas ref={canvas} aria-label={`Trang PDF ${page}`} role="img" /></div>;
}

/** Keep reading and conversation in independent, keyboard accessible panes. */
export function ReaderLayout({ children, assistant, tab, setTab, onWheel }: { onWheel?: (e: WheelEvent<HTMLDivElement>) => void; children: ReactNode; assistant?: ReactNode; tab: 'document' | 'assistant'; setTab: (tab: 'document' | 'assistant') => void }) {
  function select(next: 'document' | 'assistant') { setTab(next); document.getElementById(`reader-tab-${next}`)?.focus(); }
  return <div className={`reader-layout${assistant ? ' has-assistant' : ''}`}>
    {assistant && <div className="reader-mobile-tabs" role="tablist" aria-label="Chế độ xem" onKeyDown={e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); select(tab === 'document' ? 'assistant' : 'document'); } }}>
      {(['document', 'assistant'] as const).map(value => <button key={value} id={`reader-tab-${value}`} role="tab" aria-controls={`reader-pane-${value}`} tabIndex={tab === value ? 0 : -1} aria-selected={tab === value} onClick={() => setTab(value)}>{value === 'document' ? 'Học liệu' : 'Trợ giảng'}</button>)}
    </div>}
    <div id="reader-pane-document" role={assistant ? 'tabpanel' : 'region'} aria-labelledby={assistant ? 'reader-tab-document' : undefined} aria-label={assistant ? undefined : 'Nội dung học liệu'} tabIndex={0} className="reader-document" onWheel={onWheel} data-mobile-hidden={tab !== 'document'}>{children}</div>
    {assistant && <section id="reader-pane-assistant" role="tabpanel" aria-labelledby="reader-tab-assistant" className="reader-assistant" data-mobile-hidden={tab !== 'assistant'}>{assistant}</section>}
  </div>;
}

/** After a turn, ignore the wheel briefly so one flick does not skip pages. */
const WHEEL_PAUSE = 400;

type SourceState = { tutorPageIndex?: number; tutorVersionId?: string; ordinal?: number; returnTo: string; returnMode: 'pdf' | 'text'; returnMaterialId?: string };
const REPLACED = 'Giáo trình bạn đang đọc vừa có bản mới. Đã mở bản hiện hành từ trang 1; số trang có thể khác bản cũ.';

export function Reader() {
  const { data: me } = useMe();
  const { versionId = '' } = useParams();
  const location = useLocation();
  const routeNavigate = useNavigate();
  const [tab, setTab] = useState<'document' | 'assistant'>('document');
  const [narrow, setNarrow] = useState(() => window.innerWidth <= 760);
  useEffect(() => {
    const resize = () => setNarrow(window.innerWidth <= 760);
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  const source = (location.state as { source?: SourceState } | null)?.source;
  // RV98: a citation opened from the tutor shows the original PDF page; the source bar offers the
  // highlighted passage. Other links with a passage, and narrow screens, open the text.
  const [mode, setMode] = useState<'pdf' | 'text'>(() => window.innerWidth <= 760 || (location.search.includes('hl=') && !source) ? 'text' : 'pdf');
  const sourceBar = useRef<HTMLDivElement>(null);
  const textPanel = useRef<HTMLElement>(null);
  const docRoot = useRef<HTMLDivElement>(null);
  const proseRoot = useRef<HTMLDivElement>(null);
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get('page') ?? 1);
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
  const [zoom, setZoom] = useState(1);
  const [pdfError, setPdfError] = useState<Error | null>(null);
  const query = useQuery({ queryKey: ['reader', versionId, page], queryFn: ({ signal }) => loadPage(versionId, page, signal), retry: false, gcTime: 0, staleTime: 0 });
  const error = query.error ?? (mode === 'pdf' ? pdfError : null);
  const context = useQuery({ queryKey: ['reader-context', versionId], queryFn: ({ signal }) => readerContext(versionId, signal), retry: false, gcTime: 0 });
  const isStudent = !!context.data && me?.classes.find(c => c.class_id === context.data?.class_id)?.role === 'student';
  // Citation navigation keeps the originating conversation; list links carry no state.
  const tutorState = location.state as { tutorVersionId?: string; tutorPageIndex?: number } | null;
  const tutorVersionId = source?.tutorVersionId ?? tutorState?.tutorVersionId ?? versionId;
  const tutorPageIndex = tutorVersionId === versionId ? page - 1 : source?.tutorPageIndex ?? tutorState?.tutorPageIndex ?? 0;
  const tutorMaterialId = (location.state as { tutorMaterialId?: string } | null)?.tutorMaterialId;
  // Moving to a new version of the same material keeps the tutor panel (and its draft) mounted.
  const tutorContext = useQuery({ queryKey: ['reader-context', tutorVersionId], queryFn: ({ signal }) => readerContext(tutorVersionId, signal), retry: false, gcTime: 0, placeholderData: previous => previous && previous.material_id === tutorMaterialId ? previous : undefined });
  useRefusalWatch();
  const returning = useRef<AbortController | null>(null);
  useEffect(() => () => { returning.current?.abort(); returning.current = null; }, [location.key]);
  const backTo = context.data ? `/lop/${context.data.class_id}` : me ? homePath(me) : '/';
  // RV88: a page that sent the student here (practice) asks for a way straight back.
  const returnState = location.state as { returnTo?: string; returnLabel?: string } | null;
  const returnTo = returnState?.returnTo?.startsWith('/lop/') ? returnState.returnTo : null;
  const openedMaterials = useRef(new Set<string>());
  useEffect(() => {
    if (!context.data?.class_id || !context.data.material_id || openedMaterials.current.has(context.data.material_id)) return;
    openedMaterials.current.add(context.data.material_id);
    void sendEvent(context.data.class_id, 'material_opened', context.data.material_id);
  }, [context.data]);
  const positionError = useReadingPosition(context.data, versionId, page - 1, !!query.data && !error && !query.isFetching);
  // Keep PDF mounted and retain navigation while the next page text loads.
  const [knownPage, setKnownPage] = useState({ versionId: '', count: 0, kind: '' });
  const knownCount = knownPage.versionId === versionId ? knownPage.count : 0;
  useEffect(() => { if (query.data) setKnownPage({ versionId, count: query.data.count, kind: query.data.kind }); }, [query.data, versionId]);
  const count = query.data?.count ?? knownCount;
  function navigate(next: number) {
    if (next < 1 || next > count || next === page) return;
    const search = new URLSearchParams(params);
    search.set('page', String(next)); search.delete('hl');
    setPdfError(null); setParams(search, { state: location.state });
  }
  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      const target = e.target;
      if ((target instanceof Element && target.closest('input, textarea, select, [role=tablist], [contenteditable="true"]')) || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || error) return;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        const next = page + (e.key === 'ArrowLeft' ? -1 : 1);
        if (next < 1 || next > count) return;
        e.preventDefault();
        const search = new URLSearchParams(params); search.set('page', String(next)); search.delete('hl'); setParams(search, { state: location.state });
      }
    }
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, [count, page, params, setParams, error, location.state]);
  const highlight = params.get('hl');
  // Material that is not a PDF is always shown as text, whatever the chosen mode.
  const textShown = mode === 'text' || (!!query.data && query.data.kind !== 'pdf');
  // Scrolling past the end of a page turns it, as in a slide or PDF viewer.
  const wheel = useRef({ sum: 0, last: 0, turned: 0 });
  const enterAtBottom = useRef(false);
  function turnByWheel(e: WheelEvent<HTMLDivElement>) {
    if (narrow || error || e.ctrlKey || e.shiftKey || Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    const pane = e.currentTarget;
    const down = e.deltaY > 0;
    const atEdge = down ? pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2 : pane.scrollTop <= 1;
    const state = wheel.current;
    const now = Date.now();
    if (!atEdge || now - state.turned < WHEEL_PAUSE) { state.sum = 0; return; }
    if (now - state.last > 300 || (state.sum > 0) !== down) state.sum = 0;
    state.last = now;
    state.sum += e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;
    if (Math.abs(state.sum) < 60) return;
    state.sum = 0;
    const next = page + (down ? 1 : -1);
    if (next < 1 || next > count) return;
    state.turned = now;
    enterAtBottom.current = !down;
    navigate(next);
  }
  // A new page starts at its top, or at its bottom when the student scrolled back up to it.
  const shownPage = useRef(`${versionId}:${page}`);
  useEffect(() => {
    const pane = docRoot.current?.closest('.reader-document');
    if (!pane || (highlight && textShown)) return;
    const place = `${versionId}:${page}`;
    if (enterAtBottom.current) { pane.scrollTop = pane.scrollHeight; if (query.data) enterAtBottom.current = false; }
    else if (shownPage.current !== place) pane.scrollTop = 0;
    shownPage.current = place;
  }, [versionId, page, highlight, textShown, query.data]);
  useEffect(() => {
    if (highlight) { setMode(source && window.innerWidth > 760 ? 'pdf' : 'text'); setTab('document'); }
    else {
      const restored = (location.state as { readerMode?: 'pdf' | 'text' } | null)?.readerMode;
      if (restored) setMode(restored);
    }
  }, [location.key, location.state, highlight, source]);
  useEffect(() => {
    if (!highlight || !query.data) return;
    const frame = requestAnimationFrame(() => {
      sourceBar.current?.focus({ preventScroll: true });
      if (textShown) textPanel.current?.querySelector('mark')?.scrollIntoView?.({ block: 'center', behavior: 'auto' });
    });
    return () => cancelAnimationFrame(frame);
  }, [highlight, query.data, textShown, location.key]);
  function closeSource() { const search = new URLSearchParams(params); search.delete('hl'); setParams(search, { state: { tutorVersionId, tutorPageIndex } }); }
  async function returnToReading() {
    if (!source) { closeSource(); return; }
    if (returning.current) return;
    const returnVersion = source.returnTo.match(/^\/doc\/([^/?#]+)/)?.[1];
    // The tutor's context is loaded already; the cited page's may still be loading.
    const classId = tutorContext.data?.class_id ?? context.data?.class_id;
    // A student cannot open a version replaced meanwhile (it would 404): go to the current
    // version of the same material instead. Lecturers may still read the old one.
    if (returnVersion && source.returnMaterialId && classId && me?.classes.find(c => c.class_id === classId)?.role !== 'lecturer') {
      const controller = new AbortController(); returning.current = controller;
      try {
        const materials = await apiFetch<{ id: string; active_version_id: string | null }[]>(`/classes/${classId}/materials`, { cache: 'no-store', signal: controller.signal });
        const current = materials.find(m => m.id === source.returnMaterialId)?.active_version_id;
        if (controller.signal.aborted) return;
        if (current && current !== returnVersion) {
          routeNavigate(`/doc/${current}?page=1`, { state: { readerMode: source.returnMode, tutorVersionId: current, tutorPageIndex: 0, tutorMaterialId: source.returnMaterialId, notice: REPLACED } });
          return;
        }
      } catch { /* Fall back to the old place; the reader explains if it is gone. */ }
      finally { if (returning.current === controller) returning.current = null; }
      // The reader moved on (Back, another link) while the list was loading.
      if (controller.signal.aborted) return;
    }
    routeNavigate(source.returnTo, { state: { readerMode: source.returnMode, tutorVersionId, tutorPageIndex } });
  }
  const notice = (location.state as { notice?: string } | null)?.notice;
  if (isUnauthorized(error) || isUnauthorized(context.error) || isUnauthorized(tutorContext.error) || isUnauthorized(positionError)) return <LoginRedirect />;
  // An access error from either source wins over a transient error from the other one.
  // While the page itself fails, a refused tutor context means the cached panel must go too.
  const accessError = [query.error, mode === 'pdf' ? pdfError : null, query.isError ? context.error : null, query.isError ? tutorContext.error : null].find(e => e instanceof ApiError && [403, 404, 410].includes(e.status));
  if (accessError) return <div className="state-panel"><p role="alert">Không mở được học liệu này. Học liệu có thể đã bị thu hồi, lớp đã đóng hoặc bạn không còn quyền truy cập.</p><Button onClick={() => { setPdfError(null); void query.refetch(); }}>Thử lại</Button><Link to={backTo}>Về lớp</Link></div>;
  if (query.isPending && knownCount === 0 && !tutorContext.data) return <p className="state-panel loading-state" role="status"><span className="spinner" aria-hidden="true" />Đang tải học liệu…</p>;
  const data = query.data;
  const isPdf = (data?.kind ?? (knownPage.versionId === versionId ? knownPage.kind : null)) === 'pdf';
  const viewMode = isPdf ? mode : 'text';
  return <div className="reader-page">
    <header className="reader-topbar">
      <Link className="reader-back" to={backTo} aria-label="Về lớp">D</Link>
      <div className="reader-title"><p>{context.data?.course_name && <Link className="reader-course" to={backTo}>← {context.data.course_name}</Link>}</p><h1>{context.data?.material_title || 'Trình đọc học liệu'}</h1>{returnTo && <Link className="reader-return" to={returnTo}>← {returnState?.returnLabel ?? 'Quay lại'}</Link>}</div>
      <OutlineMenu versionId={versionId} page={page} go={navigate} />
      <div className="reader-toolbar" aria-label="Điều khiển học liệu">
        <div className="reader-view-modes" role="group" aria-label="Định dạng học liệu"><button disabled={!isPdf} aria-pressed={viewMode === 'pdf'} onClick={() => setMode('pdf')}>PDF</button><button aria-pressed={viewMode === 'text'} onClick={() => setMode('text')}>Văn bản</button></div>
        <div className="reader-pagination"><button aria-label="Trang trước" disabled={page <= 1} onClick={() => navigate(page - 1)}>‹</button>
          <form key={`${versionId}-${page}`} onSubmit={e => { e.preventDefault(); const value = Number(new FormData(e.currentTarget).get('page')); if (Number.isInteger(value)) navigate(value); }}><label className="sr-only" htmlFor="reader-page-number">Trang</label><Input id="reader-page-number" name="page" type="number" min={1} max={count} defaultValue={page} required /><span>/ {count}</span></form>
          <button aria-label="Trang sau" disabled={page >= count} onClick={() => navigate(page + 1)}>›</button>
        </div>
        {viewMode === 'pdf' && !narrow && <div className="reader-zoom"><button aria-label="Thu nhỏ" disabled={zoom <= 0.5} onClick={() => setZoom(z => Math.max(0.5, z - 0.25))}>−</button><output aria-label="Mức phóng to">{Math.round(zoom * 100)}%</output><button aria-label="Phóng to" disabled={zoom >= 2} onClick={() => setZoom(z => Math.min(2, z + 0.25))}>+</button></div>}
        <div className="reader-tools" role="group" aria-label="Công cụ"><DocSearch classId={context.data?.class_id} materialId={context.data?.material_id} /><BookmarkButton materialId={context.data?.material_id} versionId={versionId} pageIndex={page - 1} /></div>
      </div>
    </header>
    {count > 0 && <div className="reader-progress" role="progressbar" aria-label="Tiến độ đọc" aria-valuemin={1} aria-valuemax={count} aria-valuenow={page} aria-valuetext={`Trang ${page}/${count}`}><span style={{ width: `${Math.min(100, page / count * 100)}%` }} /></div>}
    {data && context.isError && <p role="alert" className="reader-notice">Không tải được ngữ cảnh trợ giảng. <Button variant="outline" onClick={() => void context.refetch()}>Thử lại trợ giảng</Button></p>}
    {positionError != null && !isUnauthorized(positionError) && <p role="status" className="reader-notice">Chưa lưu được vị trí đọc gần nhất.</p>}
    <ReaderLayout tab={tab} setTab={setTab} onWheel={turnByWheel} assistant={tutorContext.data && !errorBlocks(tutorContext) ? <SidePanel tutor={<TutorPanel key={tutorContext.data.material_id} context={tutorContext.data} pageIndex={tutorPageIndex} readingMode={viewMode} readingMaterialId={context.data?.material_id} userId={me?.id} versionId={tutorVersionId} canAskLecturer={isStudent} />} notes={context.data?.material_id ? <NotesPanel materialId={context.data.material_id} /> : null} /> : undefined}><div ref={docRoot} className="reader-doc-root">
      {(highlight || source) && <div ref={sourceBar} tabIndex={-1} className="reader-source-bar" role="region" aria-label="Đang xem nguồn"><strong><Icon name="book" />Đang xem nguồn{source?.ordinal ? ` ${source.ordinal}` : ''} · trang {page}</strong><div>{highlight && isPdf && <button onClick={() => setMode(viewMode === 'pdf' ? 'text' : 'pdf')}><Icon name={viewMode === 'pdf' ? 'search' : 'book'} />{viewMode === 'pdf' ? 'Xem đoạn được trích' : 'Xem trang PDF'}</button>}<button onClick={() => void returnToReading()}><Icon name="history" />Về chỗ đang đọc</button><button className="source-answer-back" onClick={() => { setTab('assistant'); requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>('.tutor-panel textarea')?.focus({ preventScroll: true })); }}>Về câu trả lời</button><button aria-label="Đóng nguồn" onClick={closeSource}><Icon name="close" /></button></div></div>}
      {notice && !source && <p role="status" className="reader-notice"><Icon name="alert" />{notice}</p>}
      {error && <div className="state-panel"><p role="alert">Không thể tải học liệu. Vui lòng thử lại.</p><Button onClick={() => { setPdfError(null); void query.refetch(); }}>Thử lại</Button></div>}
      {!error && viewMode === 'pdf' && <PdfPage key={versionId} versionId={versionId} page={page} zoom={zoom} onError={setPdfError} />}
      {!error && viewMode === 'text' && (!data ? <p className="state-panel loading-state" role="status"><span className="spinner" aria-hidden="true" />Đang tải học liệu…</p> : <section ref={textPanel} key={`${location.key}-${highlight}`} className={`reader-text-panel${highlight ? ' source-open' : ''}`} aria-label="Văn bản trang"><p className="metadata">Trang {data.page_label}</p>{isCodePage(data) ? <div className="reader-text reader-code">{(() => { const view = codeView(data.text, highlight); return <CodeBlock code={view.text} language={fenceLanguage(data.text.split('\n')[0])}>{view.highlight ? <HighlightedText {...view} /> : undefined}</CodeBlock>; })()}</div> : <div ref={proseRoot} className="reader-text"><HighlightedText text={reflowPageText(data.text)} highlight={highlight} /></div>}</section>)}
      {data && context.data && <SelectionMenu root={docRoot} offsetsRoot={viewMode === 'text' && !isCodePage(data) ? proseRoot : undefined} versionId={versionId} pageIndex={page - 1} pageLabel={data.page_label} title={context.data.material_title} onAsk={() => setTab('assistant')} onAskLecturer={isStudent ? text => askLecturer({ title: `Hỏi về đoạn: ${text}`, quote: text, pageIndex: page - 1 }) : undefined} />}
      {isStudent && context.data && <AskLecturerDialog classId={context.data.class_id} versionId={versionId} pageLabel={index => index === page - 1 && data ? data.page_label : String(index + 1)} />}
      {context.data && count > 0 && page >= count && <ChapterNav classId={context.data.class_id} materialId={context.data.material_id} />}
      </div>
    </ReaderLayout>
  </div>;
}
