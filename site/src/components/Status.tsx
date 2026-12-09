import type { Resource } from '../data/load';

/** Quiet placeholder while data loads, and a specific message when it fails. */
export function ResourceStatus({
  resource,
  label,
}: {
  resource: Resource<unknown>;
  label: string;
}) {
  if (resource.status === 'loading') {
    return (
      <p className="status" role="status" aria-live="polite">
        Loading {label}…
      </p>
    );
  }
  if (resource.status === 'error') {
    return (
      <div className="status status--error" role="alert">
        <p>
          <strong>The {label} could not be loaded.</strong> {resource.error.message}
        </p>
        <p className="note">
          The site reads its numbers from <code>public/data/</code>. Regenerate them with{' '}
          <code>npm run fixtures</code> or the study export.
        </p>
      </div>
    );
  }
  return null;
}
