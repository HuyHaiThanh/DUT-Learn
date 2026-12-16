import { useState, type RefObject } from 'react';
import { useMutation } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Field } from '@/pages/admin/shared';
import { CrudError } from '@/features/crud';

export function PasswordDialog({ open, onOpenChange, returnFocus }: { open: boolean; onOpenChange: (open: boolean) => void; returnFocus?: RefObject<HTMLElement> }) {
  const [mismatch, setMismatch] = useState(false);
  const [notice, setNotice] = useState('');
  const mutation = useMutation({ mutationFn: (body: { current_password: string; new_password: string }) => apiFetch<void>('/auth/password', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => { onOpenChange(false); setNotice('Đã đổi mật khẩu. Các phiên đăng nhập khác đã được thu hồi.'); },
  });
  return <>{notice && <p role="status" className="admin-success">{notice}</p>}<Dialog title="Đổi mật khẩu" description="Giữ phiên hiện tại và đăng xuất các phiên khác sau khi đổi mật khẩu." open={open} pending={mutation.isPending} trigger={<span hidden />} returnFocus={returnFocus}
    onOpenChange={next => { onOpenChange(next); setMismatch(false); mutation.reset(); }}>
    <form className="admin-form" aria-label="Đổi mật khẩu" onSubmit={e => {
      e.preventDefault(); if (mutation.isPending) return;
      if (!e.currentTarget.reportValidity()) return;
      const data = new FormData(e.currentTarget);
      const password = String(data.get('new_password'));
      mutation.reset();
      if (password.length < 10 || !password.trim()) return;
      if (password !== data.get('repeat_password')) { setMismatch(true); return; }
      setMismatch(false); mutation.mutate({ current_password: String(data.get('current_password')), new_password: password });
    }}><fieldset disabled={mutation.isPending}>
      <Field label="Mật khẩu hiện tại" name="current_password" type="password" autoComplete="current-password" required maxLength={1024} />
      <Field label="Mật khẩu mới" name="new_password" type="password" autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required />
      <Field label="Nhập lại mật khẩu mới" name="repeat_password" type="password" autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required aria-invalid={mismatch} />
    </fieldset>{mismatch && <p role="alert" className="form-error">Mật khẩu nhập lại không khớp.</p>}<CrudError error={mutation.error} />
      <Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang lưu…' : 'Lưu mật khẩu'}</Button>
    </form>
  </Dialog></>;
}
