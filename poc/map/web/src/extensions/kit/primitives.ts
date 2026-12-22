export type EvidenceState = 'simulated' | 'computed' | 'verified' | 'unknown' | 'loading' | 'stale' | 'failed';
export const evidenceLabels: Record<EvidenceState, string> = {
  simulated: 'Simulated', computed: 'Computed', verified: 'Verified metadata',
  unknown: 'Unknown', loading: 'Loading', stale: 'Stale', failed: 'Failed',
};
export function textElement<K extends keyof HTMLElementTagNameMap>(tag: K, text: string, className = '') {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
}
export function evidenceBadge(state: EvidenceState) {
  const badge = textElement('span', evidenceLabels[state], 'kit-badge');
  badge.dataset.evidence = state;
  return badge;
}
export function statusRow(state: EvidenceState, label: string, value: string | number | null) {
  const row = textElement('div', '', 'kit-status');
  row.dataset.evidence = state;
  row.append(evidenceBadge(state), textElement('strong', label), textElement('span', value === null ? 'Unknown — no value available' : String(value)));
  return row;
}
export function panel(title: string, description: string) {
  const element = textElement('section', '', 'kit-panel');
  element.setAttribute('aria-label', title);
  element.append(textElement('h2', title), textElement('p', description, 'kit-muted'));
  return element;
}
export function disclosure(title: string, content: Node) {
  const details = textElement('details', '', 'kit-disclosure');
  details.append(textElement('summary', title), content);
  return details;
}
export function legend(entries: { state: EvidenceState; text: string }[]) {
  const list = textElement('ul', '', 'kit-legend');
  for (const entry of entries) {
    const item = textElement('li', '');
    item.append(evidenceBadge(entry.state), document.createTextNode(` ${entry.text}`));
    list.append(item);
  }
  return list;
}
