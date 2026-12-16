import { useState, type ReactNode } from 'react';
import { useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { ApiError } from '@/api/client';
import { isUnauthorized } from '@/features/auth';
import { LoginRedirect } from '@/components/feedback';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';

export function CrudError({ error }: { error: Error | null }) {
  if (!error) return null;
  if (isUnauthorized(error)) return <LoginRedirect />;
  return <p role="alert" className="form-error">{error instanceof ApiError ? error.message : 'Không thể kết nối máy chủ. Vui lòng thử lại.'}</p>;
}

export function ConfirmAction({ label, short, name, description, action, queryKeys, onSuccess, toggle, disabled = false }: {
  label: string; short?: string; name: string; description: string; action: () => Promise<unknown>;
  queryKeys: QueryKey[]; onSuccess?: () => Promise<void>; toggle?: { label: string; checked: boolean }; disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({ mutationFn: action, onSuccess: async () => {
    await Promise.all(queryKeys.map(queryKey => client.invalidateQueries({ queryKey })));
    await onSuccess?.(); setOpen(false);
  } });
  return <Dialog title={label} description={description} open={open} pending={mutation.isPending} focusCancel
    onOpenChange={next => { setOpen(next); mutation.reset(); }}
    trigger={<Button variant="outline" disabled={disabled} role={toggle ? 'switch' : undefined} aria-checked={toggle?.checked} aria-label={`${toggle?.label ?? label}: ${name}`}>{toggle?.label ?? short ?? label}</Button>}>
    <div className="admin-form"><CrudError error={mutation.error} /><Button disabled={mutation.isPending} onClick={() => { if (!mutation.isPending) mutation.mutate(); }}>{mutation.isPending ? 'Đang gửi…' : 'Xác nhận'}</Button></div>
  </Dialog>;
}

export function EditAction({ label, short, name, description, children, action, queryKeys, onSuccess }: {
  label: string; short?: string; name: string; description?: string; children: ReactNode; action: (data: FormData) => Promise<unknown>;
  queryKeys: QueryKey[]; onSuccess?: () => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({ mutationFn: action, onSuccess: async () => {
    await Promise.all(queryKeys.map(queryKey => client.invalidateQueries({ queryKey })));
    await onSuccess?.(); setOpen(false);
  } });
  return <Dialog title={label} description={description ?? name} open={open} pending={mutation.isPending}
    onOpenChange={next => { setOpen(next); mutation.reset(); }} trigger={<Button variant="outline" aria-label={`${label}: ${name}`}>{short ?? label}</Button>}>
    <form className="admin-form" aria-label={label} onSubmit={e => { e.preventDefault(); if (mutation.isPending) return;
      const data = new FormData(e.currentTarget);
      const password = data.get('password');
      if (typeof password === 'string' && (password.length < 10 || !password.trim())) return;
      mutation.mutate(data); }}>
      <fieldset disabled={mutation.isPending}>{children}</fieldset><CrudError error={mutation.error} />
      <Button type="submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang lưu…' : 'Lưu thay đổi'}</Button>
    </form>
  </Dialog>;
}
