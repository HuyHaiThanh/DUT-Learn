import { expect, it } from 'vitest';
import { ApiError, noteRefusal } from './client';
import { errorBlocks } from './stale';

const state = (error: unknown, dataUpdatedAt: number) => ({ isError: error !== null, error, data: dataUpdatedAt ? ['cached'] : undefined, dataUpdatedAt });

it('giữ dữ liệu cũ khi lỗi máy chủ, ẩn khi mất quyền hoặc sau một lần bị từ chối ở nơi khác', () => {
  const loaded = Date.now() - 1000;
  noteRefusal(500);
  expect(errorBlocks(state(null, loaded))).toBe(false);
  expect(errorBlocks(state(new ApiError(503, 'x', 'x'), 0))).toBe(true); // nothing cached
  noteRefusal(404, 'DELETE'); // a write racing a delete is not a refusal of access
  expect(errorBlocks(state(new ApiError(503, 'x', 'x'), loaded))).toBe(false);
  expect(errorBlocks(state(new ApiError(404, 'x', 'x'), loaded))).toBe(true);
  noteRefusal(403, 'POST');
  expect(errorBlocks(state(new ApiError(503, 'x', 'x'), loaded))).toBe(true);
  expect(errorBlocks(state(new ApiError(503, 'x', 'x'), Date.now() + 1000))).toBe(false); // loaded after the refusal
});
