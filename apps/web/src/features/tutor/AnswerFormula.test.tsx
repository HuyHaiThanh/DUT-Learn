import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { AnswerText } from './AnswerText';

const citation = { ordinal: 1, material_title: 'Chương 3', page_index: 18, page_label: '19', excerpt: 'Maclaurin' } as never;
const show = (text: string) => render(<AnswerText text={text} citations={[citation]} open={vi.fn()} />).container;

it('hiện công thức trong dòng và công thức nhiều dòng, vẫn giữ trích dẫn', () => {
  const box = show('Khi \\(x_0 = 0\\) ta có [1]:\n\\[\nf(x) \\approx f(0) + \\frac{f\'(0)}{1!}x\n\\]\nHết.');
  expect(box.querySelectorAll('.katex')).toHaveLength(2);
  expect(box.querySelectorAll('.tutor-formula .katex-display')).toHaveLength(1);
  expect(box.querySelector('.mfrac')).not.toBeNull();
  expect(screen.getAllByRole('button')).toHaveLength(1);
  expect(box).toHaveTextContent('Hết.');
});

it('giữ nguyên công thức hỏng, phần chưa đóng và mã nguồn', () => {
  const box = show('Sai \\(\\frac{1\\) rồi \\[ chưa đóng\n`\\(a\\)`\n```c\nprintf("\\(x\\)");\n```');
  expect(box.querySelector('.katex')).toBeNull();
  expect(box).toHaveTextContent('\\(\\frac{1\\)');
  expect(box).toHaveTextContent('chưa đóng');
  expect(box.querySelector('.tutor-line code')).toHaveTextContent('\\(a\\)');
});

it('không cho công thức chèn liên kết, ảnh hay thẻ HTML', () => {
  const box = show('\\(\\href{javascript:alert(1)}{x}\\) \\(\\includegraphics{http://a.b/c.png}\\) \\(\\text{<img src=x onerror=alert(1)>}\\)');
  expect(box.querySelector('a')).toBeNull();
  expect(box.querySelector('img')).toBeNull();
});
