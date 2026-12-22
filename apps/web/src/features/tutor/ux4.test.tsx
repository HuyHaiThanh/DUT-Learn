import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CodeBlock, fenceLanguage, languageFor } from '@/components/CodeBlock';
import { HighlightedText } from '@/pages/Reader';
import { AnswerActions, answerCopy, quickQuestions } from './AnswerActions';
import { asksAboutPage, searchTerms, smallTalk } from './TutorPanel';
import type { Citation, Message } from './api';

afterEach(() => vi.unstubAllGlobals());

const citation: Citation = { id: 'c1', ordinal: 1, label: 1, material_id: 'm', material_title: 'Giáo trình', version_id: 'v', page_index: 4, page_label: '5', excerpt: 'x' };

describe('UX4 tutor helpers', () => {
  it('builds quick questions about the current page', () => {
    expect(quickQuestions('Giáo trình KTLT', '12').map(q => q.question)).toEqual([
      'Giải thích nội dung trang 12 của “Giáo trình KTLT”.',
      'Nêu một ví dụ có trong trang 12 của “Giáo trình KTLT” và giải thích ví dụ đó.',
      'Trang 12 của “Giáo trình KTLT” nói về những ý chính nào?',
    ]);
  });
  it('copies the answer with its sources and finds by keywords', () => {
    expect(answerCopy(' Đệ quy là… ', [citation])).toBe('Đệ quy là…\n\nNguồn:\n[1] Giáo trình, tr. 5');
    expect(answerCopy('Không có nguồn', [])).toBe('Không có nguồn');
    expect(searchTerms('Con trỏ hàm là gì?')).toBe('con trỏ hàm');
  });
  it('recognises questions about the open page and small talk, and nothing else', () => {
    for (const q of ['Đoạn code này làm gì?', 'trang này nói gì', 'Giải thích hàm này', 'đoạn mã trên này chạy sao']) expect(asksAboutPage(q)).toBe(true);
    for (const q of ['Hàm đệ quy là gì?', 'lớp này học gì', 'Trang bìa có gì']) expect(asksAboutPage(q)).toBe(false);
    for (const q of ['chào bạn', 'Xin chào!', 'hello', 'Em cảm ơn ạ', 'thanks']) expect(smallTalk(q)).not.toBeNull();
    for (const q of ['Chào bạn, con trỏ là gì?', 'hi vọng là gì', 'Hàm in lời chào viết sao?']) expect(smallTalk(q)).toBeNull();
  });
  it('maps file and fence names to the loaded languages', () => {
    expect(languageFor('.cpp')).toBe('cpp');
    expect(languageFor('h')).toBe('cpp');
    expect(languageFor('cobol')).toBeNull();
    expect(fenceLanguage('```py')).toBe('python');
    expect(fenceLanguage('```')).toBeNull();
  });
});

describe('code blocks', () => {
  it('keeps a cited range exact (no colouring while marked) and numbers lines', () => {
    const code = 'int a = 1;\nint b = 2;';
    const { container } = render(<CodeBlock code={code} language="cpp"><HighlightedText text={code} highlight="11-21" /></CodeBlock>);
    expect(container.querySelector('mark')?.textContent).toBe('int b = 2;');
    expect(container.querySelector('.code-gutter')?.textContent).toBe('1\n2');
    expect(container.querySelector('.hljs')).toBeNull();
  });
  it('colours code once the language is loaded, keeping the text', async () => {
    const { container } = render(<CodeBlock code={'int main() { return 0; }'} language="cpp" />);
    await waitFor(() => expect(container.querySelector('.hljs-keyword')).not.toBeNull());
    expect(container.querySelector('code')?.textContent).toBe('int main() { return 0; }');
  });
});

describe('answer actions', () => {
  const message: Message = { id: 'a1', role: 'assistant', content: 'Đáp án', status: 'ok', citations: [citation] };
  it('rates, explains why, and clears the rating', async () => {
    const fetch = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(async () => new Response(JSON.stringify({ rating: "wrong", reason: null }), { status: 200 }));
    vi.stubGlobal('fetch', fetch);
    render(<AnswerActions message={message} cited={[citation]} versionId="v" pageIndex={4} />);
    fireEvent.click(screen.getByRole('button', { name: 'Chưa đúng' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Chưa đúng' })).toHaveAttribute('aria-pressed', 'true'));
    fireEvent.click(screen.getByRole('button', { name: 'Không có trong học liệu' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Không có trong học liệu' })).toHaveAttribute('aria-pressed', 'true'));
    const bodies = fetch.mock.calls.map(([, init]) => (init as RequestInit | undefined)?.body);
    expect(bodies).toEqual([JSON.stringify({ rating: 'wrong', reason: null }), JSON.stringify({ rating: 'wrong', reason: 'not_in_source' })]);
    expect(fetch.mock.calls[0][0]).toBe('/api/tutor/messages/a1/feedback');
    fetch.mockImplementation(async () => new Response(null, { status: 204 }));
    fireEvent.click(screen.getByRole('button', { name: 'Chưa đúng' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Chưa đúng' })).toHaveAttribute('aria-pressed', 'false'));
    expect((fetch.mock.calls.at(-1)?.[1] as RequestInit).method).toBe('DELETE');
  });
  it('saves the answer as a note linked to the message', async () => {
    const fetch = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(async () => new Response(JSON.stringify({ id: "n" }), { status: 201 }));
    vi.stubGlobal('fetch', fetch);
    render(<AnswerActions message={{ ...message, my_rating: 'helpful' }} cited={[]} versionId="v" pageIndex={4} />);
    expect(screen.getByRole('button', { name: 'Hữu ích' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Lưu vào ghi chú' }));
    await screen.findByRole('button', { name: 'Đã lưu' });
    expect(JSON.parse(String((fetch.mock.calls[0][1] as RequestInit).body))).toEqual({ version_id: 'v', page_index: 4, body: 'Đáp án', source_message_id: 'a1' });
  });
});
