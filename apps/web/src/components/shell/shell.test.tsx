import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Me } from '@/api/types';
import { applyTheme, initialTheme } from '@/lib/theme';
import { relativeTime } from '@/lib/relativeTime';
import { CommandPalette, filterItems, fold, type PaletteItem } from './CommandPalette';
import { NotificationBell } from './NotificationBell';

const me: Me = { id: 'u1', email: 'sv@x.test', full_name: 'Sinh Viên', system_role: 'user', classes: [{ class_id: 'c1', role: 'student' }] };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
function Where() { const l = useLocation(); return <output aria-label="Đường dẫn">{l.pathname + l.search}</output>; }
function mount(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}<Where /></MemoryRouter></QueryClientProvider>);
}
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe('search palette', () => {
  it('matches without Vietnamese marks and on every word', () => {
    expect(fold('Đệ quy')).toBe('de quy');
    const items = [{ id: '1', label: 'Đệ quy và quay lui', hint: 'PDF · KTLT-01' }, { id: '2', label: 'Con trỏ', hint: 'Slide' }] as PaletteItem[];
    expect(filterItems(items, 'de quy').map(i => i.id)).toEqual(['1']);
    expect(filterItems(items, 'quy slide')).toEqual([]);
    expect(filterItems(items, '')).toHaveLength(2);
  });
  it('lists materials of my classes and opens the chosen one with Enter', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      if (path === '/api/classes') return json([{ id: 'c1', course_id: 'k', course_code: 'KTLT', course_name: 'Kỹ thuật lập trình', role: 'student', content_version: 1, code: 'KTLT-01', term: 't', status: 'open' }]);
      if (path === '/api/classes/c1/materials') return json([{ id: 'm1', title: 'Đệ quy', lesson_id: null, kind: 'pdf', active_version_id: 'v1', source_format: 'slides' }]);
      if (path === '/api/classes/c1/assignments') return json([{ id: 'a1', title: 'Lab nháp', status: 'draft' }]);
      throw new Error(path);
    }));
    mount(<CommandPalette me={me} open onOpenChange={() => {}} />);
    const box = screen.getByRole('combobox', { name: 'Tìm lớp, học liệu, bài tập' });
    expect(box).toHaveFocus();
    fireEvent.change(box, { target: { value: 'de quy' } });
    expect(await screen.findByRole('option', { name: /Đệ quy.*Slide · KTLT-01/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.queryByText('Lab nháp')).not.toBeInTheDocument(); // drafts are hidden from students
    fireEvent.keyDown(box, { key: 'Enter' });
    expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/doc/v1?page=1');
  });
});

describe('notification bell', () => {
  it('counts unread and due items, marks one read and follows its target', async () => {
    const calls: [string, RequestInit | undefined][] = [];
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      calls.push([path, init]);
      if (path === '/api/me/notifications') return json({ unread_count: 1, due_soon: [{ id: 'due:a1', type: 'due_soon', class_id: 'c1', class_code: 'KTLT-01', title: 'Lab 1', created_at: new Date(Date.now() + 3 * 3600e3).toISOString(), read_at: null, target: { kind: 'assignment', class_id: 'c1', id: 'a1', version_id: null } }],
        items: [
          { id: 'n1', type: 'material_published', class_id: 'c1', class_code: 'KTLT-01', title: 'Học liệu mới: Đệ quy', created_at: new Date().toISOString(), read_at: null, target: { kind: 'material', class_id: 'c1', id: 'm1', version_id: 'v1' } },
          { id: 'n2', type: 'announcement', class_id: 'c1', class_code: 'KTLT-01', title: 'Nghỉ học', created_at: '2026-01-01T00:00:00Z', read_at: '2026-01-01T01:00:00Z', target: null },
        ] });
      if (path === '/api/me/notifications/read') return new Response(null, { status: 204 });
      throw new Error(path);
    }));
    mount(<NotificationBell userId="u1" />);
    const bell = await screen.findByRole('button', { name: 'Thông báo, 2 mục mới' });
    fireEvent.pointerDown(bell, { button: 0, ctrlKey: false }); fireEvent.keyDown(bell, { key: 'Enter' });
    expect(await screen.findByText('Sắp đến hạn (24 giờ)')).toBeInTheDocument();
    expect(screen.getByText(/Nội dung không còn khả dụng/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('Học liệu mới: Đệ quy'));
    await waitFor(() => expect(calls.some(([p, i]) => p === '/api/me/notifications/read' && i?.body === JSON.stringify({ ids: ['n1'] }))).toBe(true));
    expect(screen.getByLabelText('Đường dẫn')).toHaveTextContent('/doc/v1?page=1');
  });
});

describe('theme', () => {
  it('follows the stored choice and remembers a change', () => {
    localStorage.setItem('dutlearn:theme', 'dark');
    expect(initialTheme()).toBe('dark');
    act(() => applyTheme('light', true));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('dutlearn:theme')).toBe('light');
  });
});

it('relative time in Vietnamese', () => {
  const now = Date.parse('2026-12-22T10:00:00Z');
  expect(relativeTime('2026-12-22T09:55:00Z', now)).toBe('5 phút trước');
  expect(relativeTime('2026-12-22T13:00:00Z', now)).toBe('trong 3 giờ');
  expect(relativeTime('2026-11-01T10:00:00Z', now)).toMatch(/\/2026$/);
});
