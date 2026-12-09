import type { FindingValue } from '../data/types';
import { formatCI, renderTemplate, type TemplateContext } from '../lib/format';

/**
 * Render a finding template, setting each value in bold. Numbers carry their CI as a
 * tooltip; a gate id shown by its title carries the id.
 */
export function Template({
  template,
  values,
  context,
}: {
  template: string;
  values: Record<string, FindingValue>;
  context?: TemplateContext;
}) {
  return (
    <>
      {renderTemplate(template, values, context).map((part, i) => {
        if (part.kind === 'text') return <span key={i}>{part.text}</span>;
        const v = part.value;
        const isText = v.format === 'text' || typeof v.value === 'string';
        const title = isText
          ? part.text !== String(v.value)
            ? String(v.value)
            : undefined
          : v.ci
            ? `95% CI ${formatCI(v.ci, v.format)}`
            : undefined;
        return (
          <strong key={i} className={isText ? 'tvalue' : 'num'} title={title}>
            {part.text}
          </strong>
        );
      })}
    </>
  );
}
