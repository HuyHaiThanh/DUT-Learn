import { useEffect } from 'react';

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';
/**
 * When an action removes the control that had focus (a draft moves to "Đang dùng", a dialog closes
 * after its trigger was replaced), the browser drops focus to <body> and the next Tab starts at the
 * top of the page. Remember the last focused element inside main and, if it is gone and focus is on
 * <body>, move to the first control of its nearest remaining container, else the page heading.
 */
export function useFocusRescue() {
  useEffect(() => {
    let path: Element[] = [];
    let timer = 0;
    const onIn = (event: FocusEvent) => {
      const target = event.target;
      const main = document.getElementById('main-content');
      if (!(target instanceof Element) || !main?.contains(target)) return;
      path = [];
      for (let node: Element | null = target; node && node !== main; node = node.parentElement) path.push(node);
    };
    // Browsers do not all fire focusout when the focused node is removed, so DOM changes check too.
    const check = () => {
      window.clearTimeout(timer);
      // After the removal and any dialog's own focus return have run.
      timer = window.setTimeout(() => {
        const main = document.getElementById('main-content');
        if (!main || document.activeElement !== document.body || !path.length || path[0].isConnected) return;
        const anchor = path.find(node => node.isConnected && main.contains(node));
        path = [];
        // The first control that really takes focus: one in a closed <details> or a hidden pane does not.
        for (const control of anchor?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []) {
          control.focus();
          if (document.activeElement === control) return;
        }
        const heading = main.querySelector<HTMLElement>('h1');
        if (heading && !heading.hasAttribute('tabindex')) heading.setAttribute('tabindex', '-1');
        (heading ?? main).focus({ preventScroll: true });
      }, 50);
    };
    const observer = new MutationObserver(() => { if (path.length && !path[0].isConnected) check(); });
    observer.observe(document.body, { childList: true, subtree: true });
    document.addEventListener('focusin', onIn);
    document.addEventListener('focusout', check);
    return () => { window.clearTimeout(timer); observer.disconnect(); document.removeEventListener('focusin', onIn); document.removeEventListener('focusout', check); };
  }, []);
}
