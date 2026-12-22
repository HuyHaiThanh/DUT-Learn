import { CodeBlock, fenceLanguage } from '@/components/CodeBlock';
import katex from 'katex';
import 'katex/dist/katex.min.css';
import type { ReactNode } from 'react';
import type { Citation } from './api';

export function CitationButton({ citation, open }: { citation: Citation; open: (citation: Citation) => void }) {
  const n = citation.label ?? citation.ordinal;
  return <button type="button" className="tutor-citation" title={`${citation.material_title} · tr. ${citation.page_label ?? citation.page_index + 1} — ${readableExcerpt(citation.excerpt).slice(0, 160)}`} onClick={() => open(citation)}><span aria-hidden="true">{n} · tr.{citation.page_label ?? citation.page_index + 1}</span><span className="sr-only">{`Nguồn ${n}, trang ${citation.page_label ?? citation.page_index + 1}`}</span></button>;
}

// Converted textbooks keep a placeholder where the original page had a picture or video. A source
// card shows a plain excerpt, so name it; the reader keeps the text as is for exact offsets.
// The server cuts excerpts at 300 characters (tutor/service.py), so the placeholder may also end
// the text unfinished: inside the closing asterisks ("SUPPORTED.*"), inside the word ("***SOR")
// or right after "***". Without "SORRY" that ending is only a placeholder if the excerpt was cut
// there and the "***" opens a span; one that closes bold text is the material's own.
const MEDIA_PLACEHOLDER = /\*{3}\s*SORRY\b[^*]*(?:\*{1,3}|$)/gi;
const CUT_PLACEHOLDER = /\*{3}\s*(?:S(?:O(?:R(?:R)?)?)?)?$/;
const EXCERPT_LENGTH = 300;
export function readableExcerpt(text: string) {
  const named = text.replace(MEDIA_PLACEHOLDER, '[hình minh họa]');
  const cut = CUT_PLACEHOLDER.exec(named);
  if ([...text].length < EXCERPT_LENGTH) return named;
  // The server cuts at a fixed length: drop the broken last word (and a bullet left alone).
  if (!cut) return /\s/.test(named) ? `${named.replace(/\s+\S*$/, '').replace(/[\s•*-]+$/, '')} …` : named;
  const before = named.slice(0, cut.index);
  return (before.match(/\*{3}/g)?.length ?? 0) % 2 === 0 ? `${before}[hình minh họa]` : named;
}

/**
 * Number sources in the order the answer first cites them ("1" before "2"), as a reader expects.
 * The prompt numbers them by retrieval rank; `ordinal` keeps that number for lookups and storage.
 */
export function numberByAppearance(text: string, citations: Citation[]): Citation[] {
  const order: number[] = [];
  for (const part of text.split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g)) {
    if (part.startsWith('`')) continue;
    let lastCitationEnd = -1;
    for (const match of part.matchAll(/\[(\d+)\]/g)) {
      const ordinal = Number(match[1]);
      // Same rule as AnswerText: a[1], m[1][3], f(x)[0] are array syntax unless they continue a chain of chips.
      if (/[A-Za-z_\])]/.test(part[match.index - 1] ?? '') && lastCitationEnd !== match.index) continue;
      if (!citations.some(c => c.ordinal === ordinal)) continue;
      lastCitationEnd = match.index + match[0].length;
      if (!order.includes(ordinal)) order.push(ordinal);
    }
  }
  for (const c of [...citations].sort((a, b) => a.ordinal - b.ordinal)) if (!order.includes(c.ordinal)) order.push(c.ordinal);
  return citations.map(c => ({ ...c, label: order.indexOf(c.ordinal) + 1 })).sort((a, b) => a.label - b.label);
}

/**
 * The model sometimes names a source in prose ("trong nguồn số 2") as well as with a marker.
 * "nguồn số 2" exposes the prompt's numbering and reads mechanically (RV88), so a cited one becomes
 * "học liệu [2]", which renders as the same source chip; a number that is not one of the cited
 * sources stays as written.
 */
export function relabelProse(text: string, citations: Citation[]): string {
  return text.replace(/\b([Nn])guồn\s+(?:số\s+)?(\d+)\b(\s*\[\2\])?/g, (whole, initial: string, digits: string) => {
    const citation = citations.find(c => c.ordinal === Number(digits));
    return citation ? `${initial === 'N' ? 'Học' : 'học'} liệu [${digits}]` : whole;
  });
}

/**
 * RV96: formulas the model writes as \( … \) or \[ … \]. KaTeX escapes its input and `trust: false`
 * refuses links, images and raw attributes; a formula it cannot read stays as written.
 */
function Formula({ source }: { source: string }) {
  const displayMode = source.startsWith('\\[');
  try {
    const html = katex.renderToString(source.slice(2, -2).trim(), { displayMode, throwOnError: true, trust: false, strict: 'ignore', maxSize: 10 });
    return <span className={displayMode ? 'tutor-formula' : undefined} dangerouslySetInnerHTML={{ __html: html }} />;
  } catch { return <>{source}</>; }
}

/** Only parse citation markers outside fenced and inline code; React escapes all text. */
export function AnswerText({ text, citations, open }: { text: string; citations: Citation[]; open: (citation: Citation) => void }) {
  function inline(value: string): ReactNode[] {
    return value.split(/(`[^`\n]*`|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/g).map((part, i) => {
      if (part.startsWith('`')) return <code key={i}>{part.slice(1, -1)}</code>;
      if (/^\\[([]/.test(part) && /\\[)\]]$/.test(part)) return <Formula key={i} source={part} />;
      part = relabelProse(part, citations);
      const nodes: ReactNode[] = [];
      let cursor = 0;
      let lastCitationEnd = -1;
      for (const match of part.matchAll(/\[(\d+)\]/g)) {
        const start = match.index;
        const citation = citations.find(c => c.ordinal === Number(match[1]));
        const arraySyntax = /[A-Za-z_\])]/.test(part[start - 1] ?? '') && lastCitationEnd !== start;
        nodes.push(part.slice(cursor, start));
        if (citation && !arraySyntax) {
          nodes.push(<CitationButton key={start} citation={citation} open={open} />);
          lastCitationEnd = start + match[0].length;
        } else nodes.push(match[0]);
        cursor = start + match[0].length;
      }
      nodes.push(part.slice(cursor));
      return <span key={i}>{nodes}</span>;
    });
  }
  const blocks: ReactNode[] = [];
  const lines = text.split('\n');
  for (let i = 0; i < lines.length; i++) {
    let line = lines[i];
    // A display formula may span lines: read up to its closing \].
    if (/\\\[(?!.*\\\])/.test(line)) {
      const end = lines.findIndex((next, k) => k > i && next.includes('\\]'));
      if (end > 0 && end - i <= 12 && !lines.slice(i, end).some(next => /^\s*```/.test(next))) { line = lines.slice(i, end + 1).join('\n'); i = end; }
    }
    if (/^\s*```/.test(line)) {
      const start = i;
      const code: string[] = [];
      while (++i < lines.length && !/^\s*```\s*$/.test(lines[i])) code.push(lines[i]);
      blocks.push(<CodeBlock key={start} code={code.join('\n')} language={fenceLanguage(lines[start])} />);
    } else if (/^\s*(?:[-*]|\d+\.)\s+/.test(line)) {
      blocks.push(<ul key={i}><li>{inline(line.replace(/^\s*(?:[-*]|\d+\.)\s+/, ''))}</li></ul>);
    } else blocks.push(<div className="tutor-line" key={i}>{inline(line)}</div>);
  }
  return <div className="tutor-answer">{blocks}</div>;
}
