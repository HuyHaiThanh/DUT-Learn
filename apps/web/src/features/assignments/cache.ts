import type { QueryClient } from '@tanstack/react-query';

export function reconcileAssignmentRole(client: QueryClient, classId: string, role: string) {
  client.removeQueries({ queryKey: ['assignments', classId], predicate: query =>
    ['list', 'detail'].includes(String(query.queryKey[2])) && query.queryKey[3] !== role });
}
