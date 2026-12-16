import { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { PasswordDialog } from './PasswordDialog';

function Host() {
  const [open, setOpen] = useState(true);
  return <><button onClick={() => setOpen(true)}>Mở đổi mật khẩu</button><PasswordDialog open={open} onOpenChange={setOpen} /></>;
}
function setup(status = 204) {
  const fetch = vi.fn(async () => status === 204 ? new Response(null, { status }) : new Response(JSON.stringify({ error: {
    code: status === 429 ? 'too_many_attempts' : 'invalid_current_password',
    message: status === 429 ? 'Bạn đã thử quá nhiều lần.' : 'Mật khẩu hiện tại không đúng.',
  } }), { status }));
  vi.stubGlobal('fetch', fetch);
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Host /></MemoryRouter></QueryClientProvider>);
  return fetch;
}
function fill(repeat = 'new-password') {
  fireEvent.change(screen.getByLabelText('Mật khẩu hiện tại'), { target: { value: 'old' } });
  fireEvent.change(screen.getByLabelText('Mật khẩu mới'), { target: { value: 'new-password' } });
  fireEvent.change(screen.getByLabelText('Nhập lại mật khẩu mới'), { target: { value: repeat } });
  fireEvent.click(screen.getByRole('button', { name: 'Lưu mật khẩu' }));
}
afterEach(() => vi.unstubAllGlobals());

it('không gửi mật khẩu mới khi nhập lại không khớp', () => {
  const fetch = setup(); fill('different-password');
  expect(screen.getByRole('alert')).toHaveTextContent('Mật khẩu nhập lại không khớp.');
  expect(fetch).not.toHaveBeenCalled();
});

it.each([400, 429])('giữ dialog và hiển thị lỗi máy chủ %s', async status => {
  setup(status); fill();
  expect(await screen.findByRole('alert')).toHaveTextContent(status === 400 ? 'Mật khẩu hiện tại không đúng.' : 'Bạn đã thử quá nhiều lần.');
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Lưu mật khẩu' })).toBeEnabled();
});

it('đổi thành công, gửi CSRF, đóng dialog và xóa giá trị mật khẩu khi mở lại', async () => {
  const fetch = setup(); fill();
  expect(await screen.findByRole('status')).toHaveTextContent('Đã đổi mật khẩu.');
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(path).toBe('/api/auth/password');
  expect(JSON.parse(String(init.body))).toEqual({ current_password: 'old', new_password: 'new-password' });
  expect(new Headers(init.headers).get('X-DUT-CSRF')).toBe('1');
  fireEvent.click(screen.getByRole('button', { name: 'Mở đổi mật khẩu' }));
  expect(screen.getByLabelText('Mật khẩu hiện tại')).toHaveValue('');
  expect(screen.getByLabelText('Mật khẩu mới')).toHaveValue('');
});

it.each(['short', '          '])('blocks invalid new passwords: %s', password => {
  const fetch = setup();
  fireEvent.change(screen.getByLabelText('Mật khẩu hiện tại'), { target: { value: 'old' } });
  fireEvent.change(screen.getByLabelText('Mật khẩu mới'), { target: { value: password } });
  fireEvent.change(screen.getByLabelText('Nhập lại mật khẩu mới'), { target: { value: password } });
  expect(screen.getByLabelText('Mật khẩu mới')).toHaveAttribute('minlength', '10');
  expect(screen.getByLabelText('Mật khẩu mới')).toHaveAttribute('placeholder', 'Ít nhất 10 ký tự');
  fireEvent.submit(screen.getByRole('form', { name: 'Đổi mật khẩu' }));
  expect(fetch).not.toHaveBeenCalled();
});

it.each(['short', 'mismatch', 'current'])('focuses and describes the invalid password field: %s', async scenario => {
  setup(scenario === 'current' ? 400 : 204);
  fireEvent.change(screen.getByLabelText('Mật khẩu hiện tại'), { target: { value: 'old' } });
  fireEvent.change(screen.getByLabelText('Mật khẩu mới'), { target: { value: scenario === 'short' ? 'short' : 'new-password' } });
  fireEvent.change(screen.getByLabelText('Nhập lại mật khẩu mới'), { target: { value: scenario === 'mismatch' ? 'different-password' : 'new-password' } });
  fireEvent.submit(screen.getByRole('form', { name: 'Đổi mật khẩu' }));
  const alert = await screen.findByRole('alert');
  const input = screen.getByLabelText(scenario === 'short' ? 'Mật khẩu mới' : scenario === 'mismatch' ? 'Nhập lại mật khẩu mới' : 'Mật khẩu hiện tại');
  await waitFor(() => expect(input).toHaveFocus());
  expect(alert.id).not.toBe('');
  expect(input).toHaveAttribute('aria-describedby', alert.id);
  expect(input).toHaveAttribute('aria-invalid', 'true');
});
