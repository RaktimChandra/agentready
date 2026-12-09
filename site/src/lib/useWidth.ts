import { useLayoutEffect, useRef, useState } from 'react';

/** Track an element's content width with ResizeObserver; charts lay themselves out from it. */
export function useWidth<T extends HTMLElement>(fallback = 960) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth || fallback);
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w) setWidth(Math.round(w));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fallback]);
  return [ref, width] as const;
}

/** Truncate to roughly `px` pixels of 12px IBM Plex Sans (about 6.5 px per character). */
export function fitText(text: string, px: number, charPx = 6.5): string {
  const max = Math.max(4, Math.floor(px / charPx));
  return text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`;
}
