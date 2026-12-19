import { useState } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it } from 'vitest';
import { useFocusRescue } from './focusRescue';

function Harness({ others = true, hidden = false }: { others?: boolean; hidden?: boolean }) {
  useFocusRescue();
  const [moved, setMoved] = useState(false);
  return <main id="main-content"><h1>Luyện tập</h1>
    <section aria-label="Nháp">{!moved && <button type="button" onClick={() => setMoved(true)}>Công bố</button>}{hidden && <button type="button" data-testid="hidden">Ẩn</button>}{others && <button type="button">Sửa câu khác</button>}</section>
    <section aria-label="Đang dùng">{moved && <button type="button">Ngừng dùng</button>}</section>
    <button type="button">Ngoài danh sách</button></main>;
}

it('moves focus to the remaining controls of the container when the focused button is removed', async () => {
  render(<Harness />);
  const publish = screen.getByRole('button', { name: 'Công bố' });
  publish.focus();
  fireEvent.click(publish);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Sửa câu khác' })).toHaveFocus());
});

it('skips a control that cannot take focus, such as one in a hidden pane', async () => {
  render(<Harness hidden />);
  screen.getByTestId('hidden').focus = () => undefined; // what focus() does on a display:none node
  const publish = screen.getByRole('button', { name: 'Công bố' });
  publish.focus();
  fireEvent.click(publish);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Sửa câu khác' })).toHaveFocus());
});

it('falls back to the page heading when the container is left empty', async () => {
  render(<Harness others={false} />);
  const publish = screen.getByRole('button', { name: 'Công bố' });
  publish.focus();
  fireEvent.click(publish);
  await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toHaveFocus());
});

it('leaves focus alone when it is somewhere else', async () => {
  render(<Harness />);
  const publish = screen.getByRole('button', { name: 'Công bố' });
  publish.focus();
  const outside = screen.getByRole('button', { name: 'Ngoài danh sách' });
  outside.focus();
  fireEvent.click(publish);
  await new Promise(resolve => setTimeout(resolve, 120));
  expect(outside).toHaveFocus();
});
