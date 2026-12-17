import { useSyncExternalStore } from 'react';
import { ApiError, lastRefusalAt, subscribeRefusals } from './client';

type QueryState = { isError: boolean; error: unknown; data: unknown; dataUpdatedAt: number };

/**
 * Whether a query's error must replace its content. A failed background refetch keeps cached
 * data on screen (and with it anything being typed). It is hidden when this query lost access
 * (401/403/404), and also when the server refused anything after the data was loaded: until a
 * later load succeeds, the cache may hold content the user can no longer see.
 */
export function errorBlocks(query: QueryState): boolean {
  if (!query.isError) return false;
  const accessLost = query.error instanceof ApiError && [401, 403, 404].includes(query.error.status);
  return !query.data || accessLost || query.dataUpdatedAt <= lastRefusalAt();
}

/** Re-render when the server refuses access anywhere, so errorBlocks is checked again. */
export function useRefusalWatch() { useSyncExternalStore(subscribeRefusals, lastRefusalAt); }
