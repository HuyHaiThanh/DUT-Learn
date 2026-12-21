import { useCallback, useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, NavLink, Navigate, Outlet, Route, Routes, matchPath, useLocation, useNavigate, useNavigationType } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { errorBlocks, useRefusalWatch } from '@/api/stale';
import { homePath, isUnauthorized, useMe } from '@/features/auth';
import { Brand } from '@/components/Brand';
import { Chevron, Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Landing } from '@/pages/Landing';
import { Login } from '@/pages/Login';
import { Classes } from '@/pages/Classes';
import { ClassPage } from '@/pages/ClassPage';
import { ClassLayout } from '@/pages/class/ClassLayout';
import { Assignments } from '@/pages/class/Assignments';
import { Practice } from '@/pages/class/Practice';
import { Progress } from '@/pages/class/Progress';
import { ClassNotes } from '@/pages/class/Notes';
import { Questions } from '@/pages/class/Questions';
import { Reader } from '@/pages/Reader';
import { AdminLayout } from '@/pages/admin/AdminLayout';
import { Users } from '@/pages/admin/Users';
import { Courses } from '@/pages/admin/Courses';
import { AdminClasses } from '@/pages/admin/Classes';
import { Members } from '@/pages/admin/Members';
import { LoginRedirect, RetryError, StaleNotice } from '@/components/feedback';
import { PasswordDialog } from '@/features/PasswordDialog';
import { useFocusRescue } from '@/components/focusRescue';
import { Breadcrumb } from '@/components/shell/Breadcrumb';
import { CommandPalette } from '@/components/shell/CommandPalette';
import { HelpMenu, ShortcutsDialog, ThemeToggle } from '@/components/shell/HelpMenu';
import { NotificationBell } from '@/components/shell/NotificationBell';
import { ErrorPage } from '@/components/ErrorPage';
import { useTheme } from '@/lib/theme';
import { GradebookPage } from '@/pages/class/Gradebook';
import { Tour, autoTour, markTourSeen, tourRole, tourSeen } from '@/components/shell/Tour';

function typing(target: EventTarget | null) {
  const element = target as HTMLElement | null;
  return !!element && (['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName) || element.isContentEditable);
}

/** Ctrl+K or "/" opens search, "?" the shortcuts, unless the user is typing. */
function useShellShortcuts(openSearch: () => void, openHelp: () => void) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openSearch(); return; }
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target) || document.querySelector('[role="dialog"]')) return;
      if (e.key === '/') { e.preventDefault(); openSearch(); }
      else if (e.key === '?') { e.preventDefault(); openHelp(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [openSearch, openHelp]);
}

/**
 * After an in-app navigation to another path, start the new page at the top and move focus to its
 * heading (or the main region), so keyboard and screen-reader users are not left on a link of the
 * old page or on <body>. A page that already put focus inside main (the reader's source bar, a tab
 * that stays mounted) keeps it. The first render is left alone so the skip link stays first.
 */
function useRouteFocus() {
  const { pathname } = useLocation();
  const type = useNavigationType();
  const navigationType = useRef(type);
  navigationType.current = type;
  // The path the shell last handled: the first render is skipped, and StrictMode's second effect
  // run in development sees the same path, so dev and production behave alike.
  const handled = useRef(pathname);
  useEffect(() => {
    if (handled.current === pathname) return;
    handled.current = pathname;
    const main = document.getElementById('main-content');
    if (!main) return;
    if (navigationType.current !== 'POP') window.scrollTo(0, 0);
    const active = document.activeElement;
    if (active && active !== document.body && (main.contains(active) || active.closest('[role="dialog"]'))) return;
    const heading = main.querySelector<HTMLElement>('h1');
    if (heading && !heading.hasAttribute('tabindex')) heading.setAttribute('tabindex', '-1');
    (heading ?? main).focus({ preventScroll: true });
  }, [pathname]);
}

function Shell() {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [theme, toggleTheme] = useTheme();
  const openSearch = useCallback(() => setSearchOpen(true), []);
  const openHelp = useCallback(() => setHelpOpen(true), []);
  useShellShortcuts(openSearch, openHelp);
  const userTrigger = useRef<HTMLButtonElement>(null);
  const client = useQueryClient();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const reader = pathname.startsWith('/doc/');
  const logout = useMutation({
    mutationFn: () => apiFetch('/auth/logout', { method: 'POST' }),
    onSuccess: async () => { await client.cancelQueries(); client.clear(); Object.keys(sessionStorage).filter(key => key.startsWith('dutlearn:draft:')).forEach(key => sessionStorage.removeItem(key)); navigate('/login', { replace: true }); },
    onError: async error => { if (isUnauthorized(error)) { await client.cancelQueries(); client.clear(); Object.keys(sessionStorage).filter(key => key.startsWith('dutlearn:draft:')).forEach(key => sessionStorage.removeItem(key)); navigate('/login', { replace: true }); } },
  });
  useRefusalWatch();
  useRouteFocus();
  useFocusRescue();
  // UX9: the first visit to a home page (after login) opens the tour once per account.
  const userId = me.data?.id;
  const onHome = ['/hoc', '/giang-day', '/quan-tri'].some(p => pathname === p || pathname.startsWith(`${p}/`));
  useEffect(() => { if (userId && onHome && autoTour.enabled && !tourSeen(userId)) setTourOpen(true); }, [userId, onHome]);
  // After a 401 the cached account (and the pages it unlocks) stays hidden until a load succeeds.
  const meBlocked = errorBlocks(me);
  if (isUnauthorized(me.error)) return <LoginRedirect />;
  if (meBlocked) return <main className="standalone-page"><h1>Không thể tải tài khoản</h1><RetryError retry={() => void me.refetch()} /></main>;
  if (me.isPending) return <main className="standalone-page"><p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải tài khoản…</p></main>;
  const user = me.data;
  if (!user) return <main className="standalone-page"><h1>Không thể tải tài khoản</h1><RetryError retry={() => void me.refetch()} /></main>;
  const student = user.classes.some(c => c.role === 'student');
  const lecturer = user.classes.some(c => c.role === 'lecturer');
  // A class page belongs to the section of the user's role in that class: it marks "Học tập" or
  // "Giảng dạy" as the current section (not the current page) so the top bar still says where you are.
  const classId = matchPath('/lop/:classId/*', pathname)?.params.classId;
  const classRole = user.classes.find(c => c.class_id === classId)?.role;
  const current = (to: string, role: 'student' | 'lecturer') => pathname === to || pathname.startsWith(`${to}/`) ? 'page' as const : classRole === role ? 'true' as const : undefined;
  // First and last word that start with a letter: "Quản trị viên (demo)" is "QV", not "Q(".
  const words = user.full_name.trim().split(/\s+/).filter(word => /^\p{L}/u.test(word));
  const initials = (words.length ? words.filter((_, i) => i === 0 || i === words.length - 1).map(word => word[0]).join('') : user.full_name.trim().slice(0, 1)).toUpperCase();
  return <div className={`app-shell${reader ? ' reader-shell' : ''}`}>
    <a href="#main-content" className="skip-link">Bỏ qua đến nội dung chính</a>
    {!reader && <header className="topbar"><Link to={homePath(user)} className="brand-link"><Brand /></Link>
      <button type="button" className="mobile-toggle" aria-label="Menu" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(!open)}><Icon name="menu" /></button>
      <nav id="main-nav" className="main-nav" data-open={open} aria-label="Điều hướng chính" onKeyDown={e => { if (e.key === 'Escape') { setOpen(false); document.querySelector<HTMLButtonElement>('.mobile-toggle')?.focus(); } }}>
        {student && <Link className="nav-link" to="/hoc" aria-current={current('/hoc', 'student')} onClick={() => setOpen(false)}>Học tập</Link>}
        {lecturer && <Link className="nav-link" to="/giang-day" aria-current={current('/giang-day', 'lecturer')} onClick={() => setOpen(false)}>Giảng dạy</Link>}
        {user.system_role === 'admin' && <NavLink className="nav-link" to="/quan-tri" onClick={() => setOpen(false)}>Quản trị</NavLink>}
      </nav>
      <Breadcrumb me={user} />
      <div className="shell-tools">
        <button type="button" className="shell-search" onClick={openSearch} aria-label="Tìm nhanh (Ctrl+K)"><Icon name="search" /><span className="shell-search-text">Tìm nhanh…</span><kbd className="shell-search-key">Ctrl K</kbd></button>
        <NotificationBell userId={user.id} />
        <span className="shell-wide"><ThemeToggle theme={theme} toggle={toggleTheme} /></span>
        <span className="shell-wide"><HelpMenu onShortcuts={openHelp} onTour={() => setTourOpen(true)} /></span>
      </div>
      <div className="user-menu">{/* Non-modal like a menu button: a modal menu hides #root with aria-hidden while its links stay focusable. */}<DropdownMenu modal={false}><DropdownMenuTrigger asChild><Button ref={userTrigger} variant="outline" className="user-trigger" aria-haspopup="menu"><span className="user-initials" aria-hidden="true">{initials}</span><span className="user-name">{user.full_name}</span><Chevron down /></Button></DropdownMenuTrigger><DropdownMenuContent align="end" onCloseAutoFocus={e => { if (passwordOpen) e.preventDefault(); }}><p className="break-all px-3 py-2 text-sm text-muted-foreground">{user.email}</p><DropdownMenuItem onSelect={() => setPasswordOpen(true)}>Đổi mật khẩu</DropdownMenuItem><DropdownMenuItem className="shell-narrow" onSelect={toggleTheme}>{theme === 'dark' ? 'Giao diện sáng' : 'Giao diện tối'}</DropdownMenuItem><DropdownMenuItem className="shell-narrow" onSelect={openHelp}>Phím tắt</DropdownMenuItem><DropdownMenuItem className="shell-narrow" onSelect={() => setTourOpen(true)}>Xem hướng dẫn</DropdownMenuItem><DropdownMenuItem disabled={logout.isPending} onSelect={() => logout.mutate()}>{logout.isPending ? 'Đang đăng xuất…' : 'Đăng xuất'}</DropdownMenuItem></DropdownMenuContent></DropdownMenu></div>
    </header>}
    <main id="main-content" tabIndex={-1} className="page-content">{me.isError && <StaleNotice retry={() => void client.refetchQueries({ type: 'active' })} />}<PasswordDialog open={passwordOpen} onOpenChange={setPasswordOpen} returnFocus={userTrigger} />{logout.isError && !isUnauthorized(logout.error) && <p role="alert" className="form-error">Không thể đăng xuất. Vui lòng thử lại từ menu người dùng.</p>}<Outlet context={user} /></main>
    <CommandPalette me={user} open={searchOpen} onOpenChange={setSearchOpen} />
    <ShortcutsDialog open={helpOpen} onOpenChange={setHelpOpen} />
    {user && <Tour role={tourRole(user, pathname)} open={tourOpen} onClose={() => { markTourSeen(user.id); setTourOpen(false); }} />}
  </div>;
}
function NotFound() {
  const me = useMe();
  return <ErrorPage status={404} homeTo={me.data ? homePath(me.data) : '/'} />;
}
/**
 * Names the browser tab after the visible page's h1 ("<h1> — DUTLearn", WCAG 2.4.2), following the
 * heading as data loads; the landing page sets its own title.
 */
function PageTitle() {
  useEffect(() => {
    const update = () => {
      if (document.getElementById('landing-main')) return;
      // Most specific first: "Bài tập · Kỹ thuật lập trình". A heading names itself unless its
      // data-page-title gives a better tab name (the student home's greeting, for example).
      const text = (e: Element) => (e.getAttribute('data-page-title') || e.textContent || '').replace(/\s+/g, ' ').trim();
      const marked = [...document.querySelectorAll('main [data-page-title]')].map(text).filter(Boolean).reverse();
      const heading = document.querySelector('main h1');
      const parts = marked.length ? marked : heading ? [text(heading)].filter(Boolean) : [];
      const title = parts.length ? `${parts.join(' · ')} — DUTLearn` : 'DUTLearn';
      if (document.title !== title) document.title = title;
    };
    update();
    const observer = new MutationObserver(update);
    observer.observe(document.body, { subtree: true, childList: true, characterData: true });
    return () => observer.disconnect();
  }, []);
  return null;
}

export function App() {
  return <><PageTitle /><Routes><Route path="/" element={<Landing />} /><Route path="/login" element={<Login />} /><Route element={<Shell />}><Route path="/hoc" element={<Classes role="student" />} /><Route path="/giang-day" element={<Classes role="lecturer" />} /><Route path="/quan-tri" element={<AdminLayout />}><Route index element={<Navigate to="nguoi-dung" replace />} /><Route path="nguoi-dung" element={<Users />} /><Route path="hoc-phan" element={<Courses />} /><Route path="lop-hoc-phan" element={<AdminClasses />} /><Route path="lop-hoc-phan/:classId" element={<Members />} /></Route><Route path="/lop/:classId" element={<ClassLayout />}><Route index element={<ClassPage />} /><Route path="bai-tap/*" element={<Assignments />} /><Route path="luyen-tap/*" element={<Practice />} /><Route path="tien-do" element={<Progress />} /><Route path="hoi-dap" element={<Questions />} /><Route path="hoi-dap/:questionId" element={<Questions />} /><Route path="ghi-chu" element={<ClassNotes />} /><Route path="bang-diem" element={<GradebookPage />} /></Route><Route path="/doc/:versionId" element={<Reader />} /></Route><Route path="*" element={<NotFound />} /></Routes></>;
}
