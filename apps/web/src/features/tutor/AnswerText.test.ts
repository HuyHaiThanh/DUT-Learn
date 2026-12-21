import { describe, expect, it } from 'vitest';
import { readableExcerpt, relabelProse } from './AnswerText';

// The server cuts excerpts at 300 characters.
const cutAt300 = (end: string) => `${'Mảng một chiều. '.repeat(30)}`.slice(0, 300 - end.length) + end;

describe('readableExcerpt', () => {
  const placeholder = '***SORRY, THIS MEDIA TYPE IS NOT SUPPORTED.***';

  it('names a whole placeholder and keeps the text around it', () => {
    expect(readableExcerpt(`Mảng: ${placeholder} Giải thích.`)).toBe('Mảng: [hình minh họa] Giải thích.');
  });

  it.each([placeholder.slice(0, -1), placeholder.slice(0, -2), placeholder.slice(0, -3), '***SORRY, THIS MED', '***SORRY'])(
    'names a placeholder cut after its first word: %s',
    cut => {
      expect(readableExcerpt(`Mảng: ${cut}`)).toBe('Mảng: [hình minh họa]');
    },
  );

  it.each(['***SOR', '***S', '***'])('names a placeholder cut before its first word ends: %s', cut => {
    const text = cutAt300(cut);
    expect(text).toHaveLength(300);
    expect(readableExcerpt(text)).toBe(`${text.slice(0, -cut.length)}[hình minh họa]`);
  });

  it('leaves asterisks of the material alone', () => {
    expect(readableExcerpt('Toán tử *p và **pp; SORRY không phải chỗ giữ.')).toBe('Toán tử *p và **pp; SORRY không phải chỗ giữ.');
    expect(readableExcerpt('***Sao*** ở giữa câu.')).toBe('***Sao*** ở giữa câu.');
    // Review of RV76: a short excerpt ending in "***" was not cut there.
    expect(readableExcerpt('Đây là ***rất quan trọng***')).toBe('Đây là ***rất quan trọng***');
    expect(readableExcerpt('Kết thúc mục.\n\n***')).toBe('Kết thúc mục.\n\n***');
    // Cut at 300 characters, but the "***" closes bold text.
    const bold = cutAt300('***S');
    const closing = `***${bold.slice(3)}`;
    expect(readableExcerpt(closing)).toBe(closing);
    expect(readableExcerpt(cutAt300('***s'))).toBe(cutAt300('***s'));
  });
});

describe('relabelProse (RV88)', () => {
  const cited = [{ ordinal: 1, label: 1 }, { ordinal: 3, label: 2 }] as unknown as Parameters<typeof relabelProse>[1];
  it('turns "nguồn số N" of a cited source into a source marker', () => {
    expect(relabelProse('Xem ví dụ trong nguồn số 1 chưa?', cited)).toBe('Xem ví dụ trong học liệu [1] chưa?');
    expect(relabelProse('Nguồn 3 nói rằng', cited)).toBe('Học liệu [3] nói rằng');
  });
  it('does not repeat a marker the model already wrote', () => {
    expect(relabelProse('theo nguồn 1 [1]', cited)).toBe('theo học liệu [1]');
  });
  it('keeps a number that is not a cited source', () => {
    expect(relabelProse('trong nguồn số 2', cited)).toBe('trong nguồn số 2');
  });
});
