import { useEffect, useState, type ReactNode } from 'react';
import type { LanguageFn } from 'highlight.js';
import { Icon } from '@/components/icons';

// Only the languages accepted at upload (RV87), each loaded on first use.
const LOADERS: Record<string, () => Promise<{ default: LanguageFn }>> = {
  c: () => import('highlight.js/lib/languages/c'),
  cpp: () => import('highlight.js/lib/languages/cpp'),
  java: () => import('highlight.js/lib/languages/java'),
  python: () => import('highlight.js/lib/languages/python'),
  javascript: () => import('highlight.js/lib/languages/javascript'),
  typescript: () => import('highlight.js/lib/languages/typescript'),
  csharp: () => import('highlight.js/lib/languages/csharp'),
  sql: () => import('highlight.js/lib/languages/sql'),
  go: () => import('highlight.js/lib/languages/go'),
  kotlin: () => import('highlight.js/lib/languages/kotlin'),
  php: () => import('highlight.js/lib/languages/php'),
};
const ALIASES: Record<string, string> = { 'c++': 'cpp', cc: 'cpp', cxx: 'cpp', hpp: 'cpp', h: 'cpp', py: 'python', js: 'javascript', ts: 'typescript', cs: 'csharp', 'c#': 'csharp', kt: 'kotlin', ipynb: 'python' };

export function languageFor(hint: string | null | undefined): string | null {
  const key = (hint ?? '').trim().toLowerCase().replace(/^\./, '');
  const name = ALIASES[key] ?? key;
  return name in LOADERS ? name : null;
}

/** Language named on a Markdown fence line ("```cpp"), if any. */
export function fenceLanguage(line: string | undefined): string | null {
  const match = /^\s*```\s*([\w+#.-]+)/.exec(line ?? '');
  return match ? languageFor(match[1]) : null;
}

let core: Promise<typeof import('highlight.js/lib/core').default> | null = null;
async function highlighter(language: string) {
  core ??= import('highlight.js/lib/core').then(m => m.default);
  const hljs = await core;
  if (!hljs.getLanguage(language)) hljs.registerLanguage(language, (await LOADERS[language]()).default);
  return hljs;
}

/** Escaped HTML from highlight.js for `code`, or null until (or unless) it is ready. */
function useHighlighted(code: string, language: string | null, enabled: boolean) {
  const [html, setHtml] = useState<{ code: string; html: string } | null>(null);
  useEffect(() => {
    if (!language || !enabled || code.length > 200_000) return;
    let live = true;
    highlighter(language).then(hljs => { if (live) setHtml({ code, html: hljs.highlight(code, { language, ignoreIllegals: true }).value }); }).catch(() => undefined);
    return () => { live = false; };
  }, [code, language, enabled]);
  return html?.code === code ? html.html : null;
}

/**
 * Code with line numbers and a copy button. `children` replaces the plain text when a
 * passage must stay marked (a cited range); syntax colours are then left out so the
 * marked offsets stay exact.
 */
export function CodeBlock({ code, language, children, label = 'Sao chép mã' }: { code: string; language?: string | null; children?: ReactNode; label?: string }) {
  const html = useHighlighted(code, language ?? null, children == null);
  const [copied, setCopied] = useState(false);
  const lines = code.split('\n').length;
  return <div className="code-block">
    <div className="code-toolbar"><span className="metadata">{language ?? 'Mã'}</span><button type="button" className="code-copy" onClick={() => { void navigator.clipboard?.writeText(code).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); }); }}><Icon name="copy" />{copied ? 'Đã chép' : label}</button></div>
    <div className="code-body">
      <pre className="code-gutter" aria-hidden="true">{Array.from({ length: lines }, (_, i) => i + 1).join('\n')}</pre>
      {/* highlight.js escapes the source text; only its own span markup is added. */}
      {children != null ? <pre className="code-text"><code>{children}</code></pre> : html != null ? <pre className="code-text"><code className="hljs" dangerouslySetInnerHTML={{ __html: html }} /></pre> : <pre className="code-text"><code>{code}</code></pre>}
    </div>
  </div>;
}
