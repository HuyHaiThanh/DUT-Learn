import { useEffect, useId, useRef, useState, type RefObject } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/api/client';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Field } from '@/pages/admin/shared';
import { CrudError } from '@/features/crud';

export function PasswordDialog({ open, onOpenChange, returnFocus }: { open: boolean; onOpenChange: (open: boolean) => void; returnFocus?: RefObject<HTMLElement> }) {
  const [mismatch, setMismatch] = useState(false);
  const [passwordError, setPasswordError] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const id = useId();
  function focus(name: string) { form.current?.querySelector<HTMLInputElement>(`[name="${name}"]`)?.focus(); }
  const [notice, setNotice] = useState('');
  const mutation = useMutation({ mutationFn: (body: { current_password: string; new_password: string }) => apiFetch<void>('/auth/password', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => { onOpenChange(false); setNotice('Đã đổi mật khẩu. Các phiên đăng nhập khác đã được thu hồi.'); },
  });
  const currentError = mutation.error instanceof ApiError && mutation.error.code === 'invalid_current_password';
  useEffect(() => { if (currentError && !mutation.isPending) focus('current_password'); }, [currentError, mutation.isPending]);
  return <>{notice && <p role="status" className="admin-success">{notice}</p>}<Dialog title="Đổi mật khẩu" description="Giữ phiên hiện tại và đăng xuất các phiên khác sau khi đổi mật khẩu." open={open} pending={mutation.isPending} trigger={<span hidden />} returnFocus={returnFocus}
    onOpenChange={next => { onOpenChange(next); setMismatch(false); setPasswordError(false); mutation.reset(); }}>
    <form ref={form} noValidate className="admin-form" aria-label="Đổi mật khẩu" onSubmit={e => {
      e.preventDefault(); if (mutation.isPending) return;
      const data = new FormData(e.currentTarget);
      const password = String(data.get('new_password'));
      mutation.reset();
      setMismatch(false); setPasswordError(false);
      if (!data.get('current_password')) { e.currentTarget.reportValidity(); focus('current_password'); return; }
      if (password.length < 10 || !password.trim()) { setPasswordError(true); focus('new_password'); return; }
      if (password !== data.get('repeat_password')) { setMismatch(true); focus('repeat_password'); return; }
      if (!e.currentTarget.reportValidity()) return;
      setMismatch(false); mutation.mutate({ current_password: String(data.get('current_password')), new_password: password });
    }}><fieldset disabled={mutation.isPending}>
      <Field label="Mật khẩu hiện tại" name="current_password" type="password" autoComplete="current-password" required maxLength={1024} aria-invalid={currentError || undefined} aria-describedby={currentError ? `${id}-current-error` : undefined} />
      {currentError && <p id={`${id}-current-error`} role="alert" className="form-error">{mutation.error?.message}</p>}
      <Field label="Mật khẩu mới" name="new_password" type="password" autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required aria-invalid={passwordError || undefined} aria-describedby={passwordError ? `${id}-new-error` : undefined} />
      {passwordError && <p id={`${id}-new-error`} role="alert" className="form-error">Mật khẩu mới phải có ít nhất 10 ký tự và không được toàn khoảng trắng.</p>}
      <Field label="Nhập lại mật khẩu mới" name="repeat_password" type="password" autoComplete="new-password" minLength={10} maxLength={1024} placeholder="Ít nhất 10 ký tự" required aria-invalid={mismatch} aria-describedby={mismatch ? `${id}-repeat-error` : undefined} />
      {mismatch && <p id={`${id}-repeat-error`} role="alert" className="form-error">Mật khẩu nhập lại không khớp.</p>}
    </fieldset><CrudError error={currentError ? null : mutation.error} />
      <Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang lưu…' : 'Lưu mật khẩu'}</Button>
    </form>
  </Dialog></>;
}
