import { StatusPill } from '@/components/StatusPill';
import { useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { adminKeys, createUser, resetPassword, updateUser, useAdminUsers, type AdminUser, type UserCreate } from '@/api/admin';
import { useMe, invalidateAccess } from '@/features/auth';
import { ConfirmAction, EditAction } from '@/features/crud';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Chevron } from '@/components/icons';
import { Email, Empty, Field, matches, MutationError, QueryState, SelectField, Table } from './shared';

/** The role select plus the role it showed when the dialog opened; the dialog unmounts on close, so each opening records afresh. */
function RoleField({ role }: { role: AdminUser['system_role'] }) {
  const [opened] = useState(role);
  return <><input type="hidden" name="expected_system_role" value={opened} />
    <SelectField label="Vai trò hệ thống" name="system_role" defaultValue={opened}><option value="user">Người dùng</option><option value="admin">Quản trị viên</option></SelectField></>;
}

function UserActions({ user }: { user: AdminUser }) {
  const me = useMe();
  const client = useQueryClient();
  const self = me.data?.id === user.id;
  const trigger = useRef<HTMLButtonElement>(null);
  const [action, setAction] = useState<'edit' | 'lock' | 'password' | null>(null);
  const control = (name: 'edit' | 'lock' | 'password') => ({ open: action === name, onOpenChange: (open: boolean) => setAction(open ? name : null), returnFocus: trigger });
  return <div className="material-actions">
    <DropdownMenu modal={false}><DropdownMenuTrigger asChild><Button ref={trigger} variant="outline" aria-label={`Thao tác: ${user.full_name}`}>Thao tác <Chevron down /></Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end" onCloseAutoFocus={e => { if (action) e.preventDefault(); }}>
        <DropdownMenuItem onSelect={() => setAction('edit')}>Sửa</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => setAction('password')}>Đặt lại mật khẩu</DropdownMenuItem>
        {!self && <DropdownMenuItem onSelect={() => setAction('lock')}>{user.is_active ? 'Khóa tài khoản' : 'Mở khóa tài khoản'}</DropdownMenuItem>}
      </DropdownMenuContent></DropdownMenu>
    <EditAction controlled={control('edit')} label="Sửa người dùng" name={user.full_name} queryKeys={[adminKeys.users]} onSuccess={self ? () => invalidateAccess(client) : undefined}
      action={data => {
        // Send the role only when this form changes it, compared with what the form showed when it
        // opened (the list may reload meanwhile). The server refuses it if the role has changed since (RV40).
        const role = data.get('system_role') as AdminUser['system_role'] | null;
        const opened = data.get('expected_system_role') as AdminUser['system_role'] | null;
        return updateUser(user.id, { full_name: String(data.get('full_name')), ...(self || !role || !opened || role === opened ? {} : { system_role: role, expected_system_role: opened }) });
      }}>
      <Field label="Họ tên" name="full_name" defaultValue={user.full_name} required maxLength={200} />
      {!self && <RoleField role={user.system_role} />}
    </EditAction>
    {!self && <ConfirmAction controlled={control('lock')} label={user.is_active ? 'Khóa tài khoản' : 'Mở khóa tài khoản'} name={user.full_name}
      description={user.is_active ? `Khóa ${user.full_name}? Mọi phiên đăng nhập sẽ bị thu hồi; lịch sử học tập vẫn được giữ.` : `Mở khóa ${user.full_name}? Người dùng cần đăng nhập lại.`}
      action={() => updateUser(user.id, { is_active: !user.is_active })} queryKeys={[adminKeys.users]} />}
    <EditAction controlled={control('password')} label="Đặt lại mật khẩu" name={user.full_name} description={`${user.full_name}. Mọi phiên đăng nhập của tài khoản này sẽ bị thu hồi.`}
      queryKeys={[adminKeys.users]} onSuccess={self ? () => invalidateAccess(client) : undefined} action={data => resetPassword(user.id, String(data.get('password')))}>
      <Field label="Mật khẩu mới" name="password" type="password" autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required />
    </EditAction>
  </div>;
}

const PAGE_SIZE = 10;

export function Users() {
  const users = useAdminUsers();
  const client = useQueryClient();
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState(false);
  const [visible, setVisible] = useState(false);
  const [notice, setNotice] = useState('');
  const create = useMutation({ mutationFn: createUser, onSuccess: async user => {
    setOpen(false); setVisible(false); setNotice(`Đã tạo tài khoản cho ${user.full_name}.`);
    await client.invalidateQueries({ queryKey: adminKeys.users });
  } });
  const rows = users.data?.filter(u => matches(u.full_name, u.email, search)) ?? [];
  const last = Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1);
  const current = Math.min(page, last);
  const first = current * PAGE_SIZE;
  const shown = rows.slice(first, first + PAGE_SIZE);
  const add = <Dialog title="Thêm người dùng" description="Cấp tài khoản cho người dùng tham gia hệ thống." open={open} onOpenChange={value => { setOpen(value); setVisible(false); create.reset(); }} pending={create.isPending} trigger={<Button>Thêm người dùng</Button>}>
    <form className="admin-form" aria-label="Thêm người dùng" onSubmit={e => {
      e.preventDefault(); if (create.isPending) return;
      if (!e.currentTarget.reportValidity()) return;
      const data = new FormData(e.currentTarget);
      if (String(data.get('password')).length < 10 || !String(data.get('password')).trim()) return;
      create.mutate({ full_name: String(data.get('full_name')), email: String(data.get('email')), password: String(data.get('password')), system_role: data.get('system_role') as UserCreate['system_role'] });
    }}><fieldset disabled={create.isPending}>
      <Field label="Họ tên" name="full_name" maxLength={200} required />
      <Field label="Email" name="email" type="email" autoComplete="off" required />
      <Field label="Mật khẩu tạm" name="password" type={visible ? 'text' : 'password'} autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required aria-describedby="password-help" />
      <Button type="button" variant="ghost" onClick={() => setVisible(!visible)}>{visible ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}</Button>
      <p id="password-help" className="metadata">Ít nhất 10 ký tự. Gửi mật khẩu tạm cho người dùng qua kênh riêng.</p>
      <SelectField label="Vai trò hệ thống" name="system_role" defaultValue="user"><option value="user">Người dùng</option><option value="admin">Quản trị viên</option></SelectField>
    </fieldset><MutationError error={create.error} conflict="Email này đã có tài khoản." /><Button type="submit" disabled={create.isPending}>{create.isPending ? 'Đang gửi…' : 'Tạo người dùng'}</Button></form>
  </Dialog>;
  return <section aria-labelledby="admin-users-heading"><div className="admin-heading"><h2 id="admin-users-heading" className="section-title">Người dùng</h2>{add}</div>
    {notice && <p role="status" className="admin-success">{notice}</p>}
    <QueryState queries={[users]}><div className="admin-toolbar"><Field label="Tìm theo tên hoặc email" type="search" value={search} onChange={e => { setSearch(e.target.value); setPage(0); }} /><p className="metadata">Lọc trong {users.data?.length ?? 0} người dùng đã tải<br />Không phân biệt hoa thường, có phân biệt dấu.</p></div>
      {rows.length ? <><Table label="Danh sách người dùng" headers={['Họ tên', 'Email', 'Vai trò hệ thống', 'Trạng thái', 'Thao tác']}>{shown.map(u => <tr key={u.id}><td className="admin-name">{u.full_name}</td><td className="admin-email"><Email value={u.email} /></td><td>{u.system_role === 'admin' ? 'Quản trị viên' : 'Người dùng'}</td><td><StatusPill tone={u.is_active ? 'ok' : 'neutral'} icon={u.is_active ? 'check' : 'lock'}>{u.is_active ? 'Đang hoạt động' : 'Đã khóa'}</StatusPill></td><td><UserActions user={u} /></td></tr>)}</Table>
        {last > 0 && <nav className="admin-pager" aria-label="Phân trang người dùng"><Button variant="outline" aria-disabled={current === 0} onClick={() => setPage(Math.max(0, current - 1))}>Trang trước</Button><span role="status">{first + 1}–{first + shown.length} trong {rows.length} người dùng</span><Button variant="outline" aria-disabled={current === last} onClick={() => setPage(Math.min(last, current + 1))}>Trang sau</Button></nav>}</> : <Empty>{search ? 'Không có người dùng khớp bộ lọc. Thử tên hoặc email khác.' : 'Chưa có người dùng. Chọn “Thêm người dùng” để tạo tài khoản.'}</Empty>}
    </QueryState></section>;
}
