/** In-page anchor id for a finding note, shared by the diff view and the findings panel. */
export function findingAnchor(prefix: string, index: number) {
  return `${prefix}-finding-${index}`;
}
