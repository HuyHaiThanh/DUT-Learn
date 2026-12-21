import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Brand } from '@/components/Brand';
import { Icon } from '@/components/icons';
import { Button } from '@/components/ui/button';

const COPY = {
  404: { title: 'Không tìm thấy trang', text: 'Đường dẫn này không tồn tại, đã được đổi, hoặc bạn không có quyền xem nội dung này.' },
  403: { title: 'Bạn không có quyền ở đây', text: 'Trang này dành cho vai trò khác trong lớp. Nếu bạn nghĩ đây là nhầm lẫn, hãy liên hệ giảng viên hoặc quản trị viên.' },
  500: { title: 'Máy chủ đang gặp sự cố', text: 'Yêu cầu chưa xử lý được. Hãy thử lại sau ít phút.' },
} as const;

/** A full page for 404/403/server errors: what happened, what to do, and the id to report. */
export function ErrorPage({ status, homeTo, requestId, children }: { status: 404 | 403 | 500; homeTo: string; requestId?: string; children?: ReactNode }) {
  const copy = COPY[status];
  return <main className="standalone-page error-page"><Brand /><div className="state-panel error-panel">
    <span className="error-code" aria-hidden="true"><Icon name={status === 403 ? 'lock' : status === 404 ? 'search' : 'alert'} />{status}</span>
    <h1>{copy.title}</h1><p>{copy.text}</p>{children}
    <div className="error-actions"><Button asChild><Link to={homeTo}>Về trang chủ</Link></Button><Button variant="outline" onClick={() => window.history.back()}>Quay lại</Button></div>
    {requestId && <p className="metadata">Mã yêu cầu để báo lỗi: <code>{requestId}</code></p>}
  </div></main>;
}
