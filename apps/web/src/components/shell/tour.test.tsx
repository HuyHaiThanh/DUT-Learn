import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, expect, it } from 'vitest';
import type { Me } from '@/api/types';
import { STEPS, Tour, markTourSeen, tourRole, tourSeen } from './Tour';

afterEach(() => { cleanup(); localStorage.clear(); document.body.innerHTML = ''; });

const me = (system_role: Me['system_role'], roles: ('student' | 'lecturer')[]): Me => ({ id: 'u1', email: 'a@b', full_name: 'A', system_role, classes: roles.map((role, i) => ({ class_id: `c${i}`, role })) } as Me);

it('chọn vai trò của hướng dẫn theo trang và tài khoản', () => {
  expect(tourRole(me('user', ['student']), '/hoc')).toBe('student');
  expect(tourRole(me('user', ['lecturer']), '/giang-day')).toBe('lecturer');
  expect(tourRole(me('user', ['lecturer', 'student']), '/giang-day')).toBe('lecturer');
  expect(tourRole(me('admin', []), '/quan-tri/nguoi-dung')).toBe('admin');
});

it('đánh dấu đã xem theo từng tài khoản; cờ tắt chung cho E2E', () => {
  expect(tourSeen('u1')).toBe(false);
  markTourSeen('u1');
  expect(tourSeen('u1')).toBe(true);
  expect(tourSeen('u2')).toBe(false);
  localStorage.setItem('dutlearn:tour:off', '1');
  expect(tourSeen('u2')).toBe(true);
});

function Harness() {
  const [open, setOpen] = useState(true);
  const [closed, setClosed] = useState(0);
  return <><h2 data-tour="tasks">Việc cần làm</h2><button type="button" data-tour="bell">Chuông</button>
    <Tour role="student" open={open} onClose={() => { setOpen(false); setClosed(n => n + 1); }} />
    <p>Đã đóng {closed}</p><button type="button" onClick={() => setOpen(true)}>Mở lại</button></>;
}

it('đi qua các bước, neo vào phần tử, Esc đóng và mở lại được từ đầu', () => {
  render(<Harness />);
  const dialog = screen.getByRole('dialog', { name: 'Việc hôm nay' });
  expect(dialog).toHaveTextContent('Bước 1/4');
  expect(document.querySelector('[data-tour="tasks"]')).toHaveClass('tour-target');
  expect(dialog).toHaveClass('is-anchored');
  fireEvent.click(screen.getByRole('button', { name: 'Tiếp' }));
  fireEvent.click(screen.getByRole('button', { name: 'Tiếp' }));
  // no anchor on this page: the card is centred
  const reader = screen.getByRole('dialog', { name: 'Trình đọc và trợ giảng' });
  expect(reader).not.toHaveClass('is-anchored');
  expect(document.querySelector('[data-tour="tasks"]')).not.toHaveClass('tour-target');
  fireEvent.click(screen.getByRole('button', { name: 'Trước' }));
  expect(screen.getByRole('dialog')).toHaveTextContent('Bước 2/4');
  fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('Đã đóng 1')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Mở lại' }));
  expect(screen.getByRole('dialog')).toHaveTextContent('Bước 1/4');
});

it('bước cuối có nút Xong; mỗi vai trò 3–4 bước', () => {
  for (const steps of Object.values(STEPS)) expect(steps.length).toBeGreaterThanOrEqual(3);
  render(<Tour role="admin" open onClose={() => {}} />);
  fireEvent.click(screen.getByRole('button', { name: 'Tiếp' }));
  fireEvent.click(screen.getByRole('button', { name: 'Tiếp' }));
  expect(screen.getByRole('button', { name: 'Xong' })).toBeInTheDocument();
});
