import { useQuery, type QueryClient } from '@tanstack/react-query';
import { apiFetch, ApiError } from '@/api/client';
import type { Me } from '@/api/types';

export function useMe() {
  // The error screen itself uses this query (RetryError). Retrying on mount would refetch, turn
  // the query back to pending, unmount that screen and mount it again: a request storm.
  return useQuery({ queryKey: ['me'], queryFn: () => apiFetch<Me>('/auth/me'), retry: false, retryOnMount: false });
}
export function isUnauthorized(error: unknown) { return error instanceof ApiError && error.status === 401; }
export function homePath(me: Me) {
  if (me.system_role === 'admin') return '/quan-tri';
  return me.classes.some(c => c.role === 'lecturer') ? '/giang-day' : '/hoc';
}

export async function invalidateAccess(client: QueryClient, classId?: string) {
  await Promise.all([
    client.invalidateQueries({ queryKey: ['me'] }),
    client.invalidateQueries({ queryKey: ['classes'] }),
    client.invalidateQueries({ queryKey: classId ? ['class', classId] : ['class'] }),
    client.invalidateQueries({ queryKey: classId ? ['materials', classId] : ['materials'] }),
    // Assignment detail/submission keys use assignment IDs rather than class IDs.
    client.invalidateQueries({ queryKey: ['assignments'] }),
    client.invalidateQueries({ queryKey: classId ? ['practice', classId] : ['practice'] }),
    client.invalidateQueries({ queryKey: ['progress'] }),
  ]);
}
