import type { ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ApiError } from '@/api/client';
import { LoginRedirect } from '@/components/feedback';
import { isUnauthorized } from '@/features/auth';

/** RV88: open the source in the same tab; the reader offers the way back to this page. */
export function SourceLink({ to, children }: { to: string; children: ReactNode }) {
  const location = useLocation();
  return <Link to={to} state={{ returnTo: `${location.pathname}${location.search}`, returnLabel: 'Quay lại luyện tập' }}>{children}</Link>;
}

export function PracticeError({ error }: { error: Error | null }) {
  if (!error) return null;
  if (isUnauthorized(error)) return <LoginRedirect />;
  return <p role="alert" className="form-error">{error instanceof ApiError ? error.message : 'Không thể kết nối máy chủ. Vui lòng thử lại.'}</p>;
}

export function QuestionStem({ text }: { text: string }) {
  return <div className="practice-stem">{text.split(/(```[\s\S]*?```|`[^`\n]+`)/g).map((part, i) => part.startsWith('```') ? <pre key={i}><code>{part.slice(3, -3).replace(/^[a-zA-Z0-9+#.-]*\n/, '')}</code></pre> : part.startsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : <span key={i}>{part}</span>)}</div>;
}

export function OptionText({ text }: { text: string }) {
  const looksLikeCode = /[;*&]/.test(text) && !/[^\x20-\x7e\s]/.test(text);
  return looksLikeCode && !text.includes('`') ? <code>{text}</code> : <QuestionStem text={text} />;
}
