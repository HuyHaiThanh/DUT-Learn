export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public request_id?: string, public details?: Record<string, unknown>, public retryAfter?: string) {
    super(message);
    this.name = 'ApiError';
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
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.error?.code ?? 'request_failed',
      body?.error?.message ?? 'Không thể kết nối máy chủ. Vui lòng thử lại.',
      body?.error?.request_id ?? response.headers.get('X-Request-ID') ?? undefined,
      body?.error?.details, response.headers.get('Retry-After') ?? undefined);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
