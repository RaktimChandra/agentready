import { useState } from 'react';

import './CodeBlock.css';

/** A titled code block with a copy button. Comment lines (# …) are set in a muted tone. */
export function CodeBlock({
  code,
  label,
  lang,
}: {
  code: string;
  label: string;
  lang: 'shell' | 'yaml';
}) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };
  return (
    <figure className="codeblock">
      <figcaption className="codeblock__bar">
        <span className="codeblock__label">{label}</span>
        <span className="codeblock__lang">{lang}</span>
        <button type="button" className="textbutton codeblock__copy" onClick={copy}>
          {copied ? 'Copied' : 'Copy'}
        </button>
        <span className="visually-hidden" aria-live="polite">
          {copied ? 'Copied to clipboard' : ''}
        </span>
      </figcaption>
      <pre className="codeblock__pre">
        <code>
          {code.split('\n').map((line, i) => {
            const hash = line.indexOf('#');
            const isComment = hash >= 0 && line.slice(0, hash).trim() === '';
            return (
              <span key={i} className={isComment ? 'codeblock__comment' : undefined}>
                {line}
                {'\n'}
              </span>
            );
          })}
        </code>
      </pre>
    </figure>
  );
}
