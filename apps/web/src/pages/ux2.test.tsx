import { describe, expect, it } from 'vitest';
import { durationLabel, isNewMaterial, readMinutes } from '@/features/materials';
import { dueDayLabel, dueWithin, todayLine } from './Classes';
import { openedLabel } from './ClassPage';

describe('UX2 helpers', () => {
  it('estimates reading time by format', () => {
    expect(readMinutes({ kind: 'pdf', source_format: 'slides', page_count: 44 })).toBe(44);
    expect(readMinutes({ kind: 'pdf', source_format: 'document', page_count: 10 })).toBe(20);
    expect(readMinutes({ kind: 'text', source_format: 'code', page_count: 2 })).toBe(3);
    expect(readMinutes({ kind: 'pdf', source_format: 'pdf', page_count: null })).toBeNull();
    expect(durationLabel(45)).toBe('khoảng 45 phút');
    expect(durationLabel(130)).toBe('khoảng 2 giờ 10 phút');
  });
  it('marks a material new only when published this week and not opened', () => {
    const now = Date.parse('2026-12-22T10:00:00Z');
    expect(isNewMaterial({ published_at: '2026-12-20T10:00:00Z', opened: false }, now)).toBe(true);
    expect(isNewMaterial({ published_at: '2026-12-20T10:00:00Z', opened: true }, now)).toBe(false);
    expect(isNewMaterial({ published_at: '2026-12-01T10:00:00Z', opened: false }, now)).toBe(false);
    // A lecturer view has no `opened`: never "new".
    expect(isNewMaterial({ published_at: '2026-12-20T10:00:00Z' }, now)).toBe(false);
  });
  it('labels deadlines by calendar day', () => {
    const now = new Date(2026, 11, 22, 9, 0);
    expect(dueDayLabel(new Date(2026, 11, 22, 23, 0).toISOString(), now)).toBe('hôm nay');
    expect(dueDayLabel(new Date(2026, 11, 23, 8, 0).toISOString(), now)).toBe('ngày mai');
    expect(dueDayLabel(new Date(2026, 11, 27, 8, 0).toISOString(), now)).toBe('Chủ nhật');
    expect(dueDayLabel(new Date(2026, 11, 24, 8, 0).toISOString(), now)).toBe('thứ 5');
    expect(dueDayLabel(new Date(2026, 11, 21, 8, 0).toISOString(), now)).toBe('đã quá hạn');
    expect(dueWithin(new Date(2026, 11, 28).toISOString(), 7, now.getTime())).toBe(true);
    expect(dueWithin(new Date(2027, 0, 5).toISOString(), 7, now.getTime())).toBe(false);
  });
  it('summarizes today and chapter progress', () => {
    expect(todayLine(2, 3)).toBe('Hôm nay: 2 bài đến hạn trong 7 ngày, 3 học liệu mới.');
    expect(todayLine(0, 1)).toBe('Hôm nay: 1 học liệu mới.');
    expect(todayLine(0, 0)).toBeNull();
    expect(openedLabel([{ opened: true }, { opened: false }, { opened: true }])).toBe('2/3 mục đã mở');
    expect(openedLabel([])).toBeNull();
  });
});
