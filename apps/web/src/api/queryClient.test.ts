import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { expect, it } from 'vitest';
import { AppQueryClient } from './queryClient';

// Reproduces the E2E race: the first list fetch is still in flight when a
// mutation commits and invalidates; the server had read the list before the write.
async function race(client: QueryClient) {
  const rows: string[] = ['old'];
  let calls = 0;
  let releaseFirst!: () => void;
  const firstGate = new Promise<void>(resolve => { releaseFirst = resolve; });
  const observer = new QueryObserver(client, {
    queryKey: ['materials'],
    queryFn: async () => {
      calls += 1;
      const snapshot = [...rows];
      if (calls === 1) await firstGate;
      return snapshot;
    },
  });
  const unsubscribe = observer.subscribe(() => {});
  await Promise.resolve();
  rows.push('new');
  const invalidated = client.invalidateQueries({ queryKey: ['materials'] });
  releaseFirst();
  await invalidated;
  const data = client.getQueryData<string[]>(['materials']);
  unsubscribe();
  return { data, calls };
}

it('plain QueryClient keeps the stale first response (documents the race)', async () => {
  const { data, calls } = await race(new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  expect(calls).toBe(1);
  expect(data).toEqual(['old']);
});

it('AppQueryClient refetches after the write when the first fetch is in flight', async () => {
  const { data, calls } = await race(new AppQueryClient({ defaultOptions: { queries: { retry: false } } }));
  expect(calls).toBe(2);
  expect(data).toEqual(['old', 'new']);
});
