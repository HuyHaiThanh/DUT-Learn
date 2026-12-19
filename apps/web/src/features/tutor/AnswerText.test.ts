import { describe, expect, it } from 'vitest';
import { readableExcerpt } from './AnswerText';

describe('readableExcerpt', () => {
  const placeholder = '***SORRY, THIS MEDIA TYPE IS NOT SUPPORTED.***';

  it('names a whole placeholder and keeps the text around it', () => {
    expect(readableExcerpt(`Mảng: ${placeholder} Giải thích.`)).toBe('Mảng: [hình minh họa] Giải thích.');
  });

  it.each([
    placeholder.slice(0, -1),
    placeholder.slice(0, -2),
    placeholder.slice(0, -3),
    '***SORRY, THIS MED',
    '***SORRY',
    '***SOR',
    '***S',
    '***',
  ])('names a placeholder cut off at the end of the excerpt: %s', cut => {
    expect(readableExcerpt(`Mảng: ${cut}`)).toBe('Mảng: [hình minh họa]');
  });

  it('leaves other asterisks and words alone', () => {
    expect(readableExcerpt('Toán tử *p và **pp; SORRY không phải chỗ giữ.')).toBe('Toán tử *p và **pp; SORRY không phải chỗ giữ.');
    expect(readableExcerpt('***Sao*** ở giữa câu.')).toBe('***Sao*** ở giữa câu.');
  });
});
