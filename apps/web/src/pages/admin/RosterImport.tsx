import { useId, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '@/api/client';
import { adminKeys } from '@/api/admin';
import { invalidateAccess } from '@/features/auth';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { MutationError } from './shared';
import '@/features/lecturer/lecturer.css';

/** UX8: POST /admin/classes/{id}/members/import (dry run, then the real import). */
interface RosterRow { row: number; email: string; full_name: string; role: 'student' | 'lecturer' | null; action: 'create_user' | 'enroll' | 'already_member' | 'error'; message: string }
interface ImportResult { dry_run: boolean; rows: RosterRow[]; created: number; enrolled: number; already_member: number; errors: number; credentials: { email: string; temp_password: string }[] }

const ACTION: Record<RosterRow['action'], string> = { create_user: 'Tạo tài khoản', enroll: 'Ghi danh', already_member: 'Đã là thành viên', error: 'Lỗi' };
const SAMPLE = '\ufeffemail,full_name,role\n102220108@sv1.dut.udn.vn,Nguyễn Văn A,student\ngv.moi@dut.udn.vn,Trần Thị B,lecturer\n';

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function credentialsCsv(rows: ImportResult['credentials']) {
  const quote = (v: string) => `"${v.replace(/"/g, '""')}"`;
  return '\ufeffemail,mat_khau_tam\n' + rows.map(r => `${quote(r.email)},${quote(r.temp_password)}`).join('\n') + '\n';
}

export function RosterImport({ classId }: { classId: string }) {
  const id = useId();
  const client = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const send = (dryRun: boolean) => {
    const body = new FormData();
    if (file) body.append('file', file);
    return apiFetch<ImportResult>(`/admin/classes/${classId}/members/import?dry_run=${dryRun}`, { method: 'POST', body });
  };
  const check = useMutation({ mutationFn: () => send(true), onSuccess: data => { setPreview(data); setDone(null); } });
  const apply = useMutation({
    mutationFn: () => send(false),
    onSuccess: async data => {
      setDone(data); setPreview(null);
      if (data.credentials.length) download('mat-khau-tam.csv', credentialsCsv(data.credentials));
      await client.invalidateQueries({ queryKey: adminKeys.members(classId) });
      await client.invalidateQueries({ queryKey: adminKeys.users });
      await invalidateAccess(client, classId);
    },
  });
  const busy = check.isPending || apply.isPending;
  return <section className="admin-enroll" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`} className="row-title">Nhập danh sách từ CSV</h3>
    <p className="metadata">Cột: <code>email</code>, <code>full_name</code>, <code>role</code> (student hoặc lecturer, mặc định student). UTF-8, phân cách bằng dấu phẩy hoặc chấm phẩy, tối đa 500 dòng.{' '}
      <button type="button" className="link-button" onClick={() => download('mau-danh-sach-lop.csv', SAMPLE)}>Tải tệp mẫu</button></p>
    <div className="form-field"><Label htmlFor={`${id}-file`}>Tệp CSV</Label>
      <input id={`${id}-file`} type="file" accept=".csv,text/csv" disabled={busy} onChange={e => { setFile(e.target.files?.[0] ?? null); setPreview(null); check.reset(); apply.reset(); }} /></div>
    <div className="practice-actions"><Button type="button" variant="outline" disabled={!file || busy} onClick={() => check.mutate()}>{check.isPending ? 'Đang kiểm tra…' : 'Xem trước'}</Button></div>
    <MutationError error={check.error} />
    {preview && <div className="roster-preview">
      <p role="status">{preview.created} tài khoản mới · {preview.enrolled} ghi danh · {preview.already_member} đã là thành viên · {preview.errors} dòng lỗi</p>
      <div className="gradebook-scroll" tabIndex={0} role="region" aria-label="Xem trước danh sách"><table className="gradebook-table"><thead><tr><th scope="col">Dòng</th><th scope="col">Email</th><th scope="col">Họ tên</th><th scope="col">Vai trò</th><th scope="col">Thao tác</th></tr></thead>
        <tbody>{preview.rows.map(r => <tr key={r.row} className={`action-${r.action}`}><td>{r.row}</td><td>{r.email}</td><td>{r.full_name}</td><td>{r.role === 'lecturer' ? 'Giảng viên' : r.role === 'student' ? 'Sinh viên' : ''}</td><td><strong>{ACTION[r.action]}</strong> <span className="metadata">{r.message}</span></td></tr>)}</tbody></table></div>
      {preview.errors > 0 ? <p className="form-error">Còn {preview.errors} dòng lỗi. Sửa tệp rồi xem trước lại; hệ thống không nhập một phần.</p>
        : <Button type="button" disabled={busy || preview.created + preview.enrolled === 0} onClick={() => apply.mutate()}>{apply.isPending ? 'Đang nhập…' : `Xác nhận nhập ${preview.created + preview.enrolled} người`}</Button>}
    </div>}
    <MutationError error={apply.error} />
    {done && <div role="status" className="admin-success">
      <p>Đã tạo {done.created} tài khoản và ghi danh {done.created + done.enrolled} người vào lớp.</p>
      {done.credentials.length > 0 && <><p className="roster-warning">Tệp mat-khau-tam.csv chứa mật khẩu tạm của {done.credentials.length} tài khoản mới và chỉ được tạo lần này. Hãy lưu và gửi riêng cho từng người; họ nên đổi mật khẩu sau lần đăng nhập đầu.</p>
        <Button type="button" variant="outline" onClick={() => download('mat-khau-tam.csv', credentialsCsv(done.credentials))}>Tải lại mat-khau-tam.csv</Button></>}
    </div>}
  </section>;
}
