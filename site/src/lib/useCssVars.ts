import { useEffect, useState } from 'react';

function read(names: readonly string[]): string[] {
  const style = getComputedStyle(document.documentElement);
  return names.map((n) => style.getPropertyValue(n).trim());
}

/** Read CSS custom properties and re-read them when the theme changes. */
export function useCssVars(names: readonly string[]): string[] {
  const key = names.join('|');
  const [values, setValues] = useState<string[]>(() => read(names));
  useEffect(() => {
    const list = key.split('|');
    const update = () => setValues(read(list));
    update();
    const mo = new MutationObserver(update);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)');
    mq?.addEventListener('change', update);
    return () => {
      mo.disconnect();
      mq?.removeEventListener('change', update);
    };
  }, [key]);
  return values;
}
