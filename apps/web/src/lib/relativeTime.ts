/** "vừa xong", "5 phút trước", "trong 3 giờ", or the date for anything older than a week. */
export function relativeTime(iso: string, now = Date.now()): string {
  const diff = new Date(iso).getTime() - now;
  const future = diff > 0;
  const minutes = Math.round(Math.abs(diff) / 60_000);
  const say = (value: number, unit: string) => future ? `trong ${value} ${unit}` : `${value} ${unit} trước`;
  if (minutes < 1) return future ? 'sắp tới' : 'vừa xong';
  if (minutes < 60) return say(minutes, 'phút');
  const hours = Math.round(minutes / 60);
  if (hours < 24) return say(hours, 'giờ');
  const days = Math.round(hours / 24);
  if (days <= 7) return say(days, 'ngày');
  const date = new Date(iso);
  return `${String(date.getDate()).padStart(2, '0')}/${String(date.getMonth() + 1).padStart(2, '0')}/${date.getFullYear()}`;
}
