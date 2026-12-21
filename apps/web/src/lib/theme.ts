import { useSyncExternalStore } from 'react';

export type Theme = 'light' | 'dark';
const KEY = 'dutlearn:theme';
const listeners = new Set<() => void>();

function stored(): Theme | null {
  try { const value = localStorage.getItem(KEY); return value === 'dark' || value === 'light' ? value : null; } catch { return null; }
}

/** The user's last choice, else the operating system's preference. */
export function initialTheme(): Theme {
  return stored() ?? (typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}

export function currentTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export function applyTheme(theme: Theme, remember = false) {
  document.documentElement.dataset.theme = theme;
  if (remember) { try { localStorage.setItem(KEY, theme); } catch { /* private mode: not remembered */ } }
  listeners.forEach(listener => listener());
}

export function useTheme(): [Theme, () => void] {
  const theme = useSyncExternalStore(listener => { listeners.add(listener); return () => { listeners.delete(listener); }; }, currentTheme, () => 'light' as Theme);
  return [theme, () => applyTheme(theme === 'dark' ? 'light' : 'dark', true)];
}
