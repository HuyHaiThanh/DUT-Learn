import { ApiError } from './client';

const accessLostAt = new Map<string, number>();

type QueryState = { isError: boolean; error: unknown; data: unknown; errorUpdatedAt: number; dataUpdatedAt: number };

/**
 * Whether a query's error must replace its content. A failed background refetch keeps cached
 * data on screen (and with it anything being typed); losing access (401/403/404) hides it, and
 * it stays hidden until a later load succeeds, also across remounts.
 */
export function errorBlocks(query: QueryState, key: string): boolean {
  const accessLost = query.error instanceof ApiError && [401, 403, 404].includes(query.error.status);
  if (accessLost && query.errorUpdatedAt > (accessLostAt.get(key) ?? 0)) accessLostAt.set(key, query.errorUpdatedAt);
  return query.isError && (!query.data || accessLost || query.dataUpdatedAt < (accessLostAt.get(key) ?? 0));
}
