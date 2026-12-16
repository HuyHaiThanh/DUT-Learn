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

async function inFlight(client: QueryClient, enabledObserver: boolean) {
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let calls = 0;
  const queryFn = async () => { calls += 1; await gate; return calls; };
  const observer = new QueryObserver(client, { queryKey: ['k'], queryFn, enabled: enabledObserver });
  const unsubscribe = observer.subscribe(() => {});
  if (!enabledObserver) void client.prefetchQuery({ queryKey: ['k'], queryFn });
  await Promise.resolve();
  const fetching = () => client.getQueryState(['k'])?.fetchStatus;
  return { release, unsubscribe, fetching, calls: () => calls };
}

it('does not cancel when refetchType is none', async () => {
  const client = new AppQueryClient({ defaultOptions: { queries: { retry: false } } });
  const run = await inFlight(client, true);
  await client.invalidateQueries({ queryKey: ['k'], refetchType: 'none' });
  expect(run.fetching()).toBe('fetching');
  run.release(); run.unsubscribe();
});

it('does not cancel when cancelRefetch is false', async () => {
  const client = new AppQueryClient({ defaultOptions: { queries: { retry: false } } });
  const run = await inFlight(client, true);
  const done = client.invalidateQueries({ queryKey: ['k'] }, { cancelRefetch: false });
  run.release();
  await done;
  expect(run.calls()).toBe(1);
  run.unsubscribe();
});

it('does not cancel an inactive fetch it will not refetch', async () => {
  const client = new AppQueryClient({ defaultOptions: { queries: { retry: false } } });
  const run = await inFlight(client, false);
  await client.invalidateQueries({ queryKey: ['k'] });
  expect(run.fetching()).toBe('fetching');
  run.release(); run.unsubscribe();
});
