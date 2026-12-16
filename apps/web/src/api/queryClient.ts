import { QueryClient, type InvalidateOptions, type InvalidateQueryFilters, type QueryClientConfig } from '@tanstack/react-query';

/**
 * TanStack Query does not cancel an in-flight first fetch (no data yet) when a
 * query is invalidated: the refetch joins that fetch, whose response may have
 * been read before the mutation committed. A list loaded on page open would
 * then miss the item just created and never refetch. Cancelling first makes
 * every invalidation start a fresh request after the write.
 */
export class AppQueryClient extends QueryClient {
  constructor(config?: QueryClientConfig) { super(config); }

  override async invalidateQueries(filters?: InvalidateQueryFilters, options?: InvalidateOptions): Promise<void> {
    // Cancel only what TanStack is about to refetch, and honour opt-outs.
    if (filters?.refetchType !== 'none' && options?.cancelRefetch !== false) {
      await this.cancelQueries({ ...filters, type: filters?.refetchType ?? filters?.type ?? 'active' });
    }
    return super.invalidateQueries(filters, options);
  }
}
