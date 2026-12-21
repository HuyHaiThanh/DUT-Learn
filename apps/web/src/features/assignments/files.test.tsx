import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { FilePicker, fileProblem, filesOk, formatSize } from './files';

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);

describe('UX6 files', () => {
  it('applies the server rules per file', () => {
    expect(fileProblem({ name: 'main.CPP', size: 10 })).toBeNull();
    expect(fileProblem({ name: 'virus.exe', size: 10 })).toBe('Không nhận loại tệp này.');
    expect(fileProblem({ name: 'Makefile', size: 10 })).toBe('Không nhận loại tệp này.');
    expect(fileProblem({ name: 'big.zip', size: 10 * 1024 * 1024 + 1 })).toBe('Lớn hơn 10 MB.');
    expect(filesOk([file('a.py'), file('b.md')])).toBe(true);
    expect(filesOk(Array.from({ length: 6 }, (_, i) => file(`f${i}.py`)))).toBe(false);
    expect(formatSize(512)).toBe('512 B');
    expect(formatSize(2048)).toBe('2 KB');
    expect(formatSize(1.5 * 1024 * 1024)).toBe('1,5 MB');
  });
  it('lists picked files with their problems and removes one', () => {
    const onChange = vi.fn();
    render(<FilePicker files={[file('main.cpp'), file('run.exe')]} onChange={onChange} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Không nhận loại tệp này.');
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ run.exe' }));
    expect(onChange.mock.calls[0][0].map((f: File) => f.name)).toEqual(['main.cpp']);
  });
});
