import { useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, NavLink, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { apiFetch } from '@/api/client';
import { errorBlocks } from '@/api/stale';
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
import { Reader } from '@/pages/Reader';
import { AdminLayout } from '@/pages/admin/AdminLayout';
import { Users } from '@/pages/admin/Users';
import { Courses } from '@/pages/admin/Courses';
import { AdminClasses } from '@/pages/admin/Classes';
import { Members } from '@/pages/admin/Members';
import { LoginRedirect, RetryError, StaleNotice } from '@/components/feedback';
import { PasswordDialog } from '@/features/PasswordDialog';

function Shell() {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const userTrigger = useRef<HTMLButtonElement>(null);
  const client = useQueryClient();
  const navigate = useNavigate();
  const reader = useLocation().pathname.startsWith('/doc/');
  const logout = useMutation({
    mutationFn: () => apiFetch('/auth/logout', { method: 'POST' }),
    onSuccess: async () => { await client.cancelQueries(); client.clear(); Object.keys(sessionStorage).filter(key => key.startsWith('dutlearn:draft:')).forEach(key => sessionStorage.removeItem(key)); navigate('/login', { replace: true }); },
    onError: async error => { if (isUnauthorized(error)) { await client.cancelQueries(); client.clear(); Object.keys(sessionStorage).filter(key => key.startsWith('dutlearn:draft:')).forEach(key => sessionStorage.removeItem(key)); navigate('/login', { replace: true }); } },
  });
  // After a 401 the cached account (and the pages it unlocks) stays hidden until a load succeeds.
  const meBlocked = errorBlocks(me, 'me');
  if (isUnauthorized(me.error)) return <LoginRedirect />;
  if (meBlocked) return <main className="standalone-page"><h1>Không thể tải tài khoản</h1><RetryError retry={() => void me.refetch()} /></main>;
  if (me.isPending) return <main className="standalone-page"><p role="status" className="state-panel"><span className="spinner" aria-hidden="true" />Đang tải tài khoản…</p></main>;
  const user = me.data;
  if (!user) return <main className="standalone-page"><h1>Không thể tải tài khoản</h1><RetryError retry={() => void me.refetch()} /></main>;
  const student = user.classes.some(c => c.role === 'student');
  const lecturer = user.classes.some(c => c.role === 'lecturer');
  const initials = user.full_name.trim().split(/\s+/).filter((_, i, names) => i === 0 || i === names.length - 1).map(name => name[0]).join('');
  return <div className={`app-shell${reader ? ' reader-shell' : ''}`}>
    <a href="#main-content" className="skip-link">Bỏ qua đến nội dung chính</a>
    {!reader && <header className="topbar"><Link to={homePath(user)} className="brand-link"><Brand /></Link>
      <button type="button" className="mobile-toggle" aria-label="Menu" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(!open)}><Icon name="menu" /></button>
      <nav id="main-nav" className="main-nav" data-open={open} aria-label="Điều hướng chính" onKeyDown={e => { if (e.key === 'Escape') { setOpen(false); document.querySelector<HTMLButtonElement>('.mobile-toggle')?.focus(); } }}>
        {student && <NavLink className="nav-link" to="/hoc" onClick={() => setOpen(false)}>Học tập</NavLink>}
        {lecturer && <NavLink className="nav-link" to="/giang-day" onClick={() => setOpen(false)}>Giảng dạy</NavLink>}
        {user.system_role === 'admin' && <NavLink className="nav-link" to="/quan-tri" onClick={() => setOpen(false)}>Quản trị</NavLink>}
      </nav>
      <div className="user-menu"><DropdownMenu><DropdownMenuTrigger asChild><Button ref={userTrigger} variant="outline" className="user-trigger" aria-haspopup="menu"><span className="user-initials" aria-hidden="true">{initials}</span><span className="user-name">{user.full_name}</span><Chevron down /></Button></DropdownMenuTrigger><DropdownMenuContent align="end" onCloseAutoFocus={e => { if (passwordOpen) e.preventDefault(); }}><p className="break-all px-3 py-2 text-sm text-muted-foreground">{user.email}</p><DropdownMenuItem onSelect={() => setPasswordOpen(true)}>Đổi mật khẩu</DropdownMenuItem><DropdownMenuItem disabled={logout.isPending} onSelect={() => logout.mutate()}>{logout.isPending ? 'Đang đăng xuất…' : 'Đăng xuất'}</DropdownMenuItem></DropdownMenuContent></DropdownMenu></div>
    </header>}
    <main id="main-content" tabIndex={-1} className="page-content">{me.isError && <StaleNotice retry={() => void client.refetchQueries({ type: 'active', predicate: query => query.state.status === 'error' })} />}<PasswordDialog open={passwordOpen} onOpenChange={setPasswordOpen} returnFocus={userTrigger} />{logout.isError && !isUnauthorized(logout.error) && <p role="alert" className="form-error">Không thể đăng xuất. Vui lòng thử lại từ menu người dùng.</p>}<Outlet context={user} /></main>
  </div>;
}
function NotFound() {
  const me = useMe();
  return <main className="standalone-page"><Brand /><div className="state-panel"><p className="metadata">404</p><h1>Không tìm thấy trang</h1><p>Đường dẫn này không tồn tại hoặc đã được thay đổi.</p><Button asChild><Link to={me.data ? homePath(me.data) : '/'}>Về trang chủ</Link></Button></div></main>;
}
export function App() {
  return <Routes><Route path="/" element={<Landing />} /><Route path="/login" element={<Login />} /><Route element={<Shell />}><Route path="/hoc" element={<Classes role="student" />} /><Route path="/giang-day" element={<Classes role="lecturer" />} /><Route path="/quan-tri" element={<AdminLayout />}><Route index element={<Navigate to="nguoi-dung" replace />} /><Route path="nguoi-dung" element={<Users />} /><Route path="hoc-phan" element={<Courses />} /><Route path="lop-hoc-phan" element={<AdminClasses />} /><Route path="lop-hoc-phan/:classId" element={<Members />} /></Route><Route path="/lop/:classId" element={<ClassLayout />}><Route index element={<ClassPage />} /><Route path="bai-tap/*" element={<Assignments />} /><Route path="luyen-tap/*" element={<Practice />} /><Route path="tien-do" element={<Progress />} /></Route><Route path="/doc/:versionId" element={<Reader />} /></Route><Route path="*" element={<NotFound />} /></Routes>;
}
