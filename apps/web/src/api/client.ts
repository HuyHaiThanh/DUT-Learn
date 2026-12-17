export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public request_id?: string, public details?: Record<string, unknown>, public retryAfter?: string) {
    super(message);
    this.name = 'ApiError';
  }
}

let refusedAt = 0;
const refusalListeners = new Set<() => void>();
/** When the server last refused access (401/403, or 404 on a read): cached data older than this is suspect. */
export function lastRefusalAt() { return refusedAt; }
/** For useSyncExternalStore: views re-render (and re-check cached data) after a refusal. */
export function subscribeRefusals(listener: () => void) { refusalListeners.add(listener); return () => { refusalListeners.delete(listener); }; }
export function noteRefusal(status: number, method = 'GET') {
  if (status === 401 || status === 403 || (status === 404 && ['GET', 'HEAD'].includes(method.toUpperCase()))) {
    refusedAt = Date.now();
    refusalListeners.forEach(listener => listener());
  }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!['GET', 'HEAD', 'OPTIONS'].includes((init.method ?? 'GET').toUpperCase())) {
    headers.set('X-DUT-CSRF', '1');
  }
  if (typeof init.body === 'string' && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  const response = await fetch(`/api${path}`, { ...init, headers, credentials: 'include' });
  if (!response.ok) {
    noteRefusal(response.status, init.method);
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.error?.code ?? 'request_failed',
      body?.error?.message ?? 'Không thể kết nối máy chủ. Vui lòng thử lại.',
      body?.error?.request_id ?? response.headers.get('X-Request-ID') ?? undefined,
      body?.error?.details, response.headers.get('Retry-After') ?? undefined);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
