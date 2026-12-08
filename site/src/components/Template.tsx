import type { FindingValue } from '../data/types';
import { formatCI, renderTemplate } from '../lib/format';

/** Render a finding template, setting each number in bold with its CI as a tooltip. */
export function Template({
  template,
  values,
}: {
  template: string;
  values: Record<string, FindingValue>;
}) {
  return (
    <>
      {renderTemplate(template, values).map((part, i) =>
        part.kind === 'text' ? (
          <span key={i}>{part.text}</span>
        ) : (
          <strong
            key={i}
            className="num"
            title={
              part.value.ci ? `95% CI ${formatCI(part.value.ci, part.value.format)}` : undefined
            }
          >
            {part.text}
          </strong>
        ),
      )}
    </>
  );
}
