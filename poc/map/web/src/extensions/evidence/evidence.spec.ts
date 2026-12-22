import { test, expect } from '@playwright/test';
import { assessEvidence, exampleEvidence } from './model';
import { createEvidenceAdapter } from './adapter';
test('provenance and frozen cutoff', () => {
  const records = exampleEvidence('st-johns', '2027-01-10T01:30:00Z', '2027-01-10T00:00:00Z');
  expect(records).toHaveLength(4);
  expect(records.map(r => assessEvidence(r).state)).toEqual(['simulated', 'computed', 'verified', 'unknown']);
  expect(assessEvidence(records[0]).sourceAgeMinutes).toBe(60);
  expect(assessEvidence({ ...records[0], value: 0 }).value).toBe(0);
  for (const patch of [{ receipt: '2027-01-10T00:00:01Z' }, { sourceId: null }, { method: null }, { value: null }, { receipt: null }, { cutoff: 'bad' }, { value: NaN }]) {
    const result = assessEvidence({ ...records[2], ...patch });
    expect(result.state).toBe('unknown'); expect(result.value).toBeNull();
  }
  expect(assessEvidence({ ...records[0], release: null }).sourceAgeMinutes).toBeNull();
  expect(exampleEvidence('arbitrary-pin', records[0].validTime, records[0].cutoff).every(r => assessEvidence(r).value === null)).toBe(true);
  expect(exampleEvidence('whitbourne', null, records[0].cutoff).every(r => assessEvidence(r).value === null)).toBe(true);
});
for (const width of [320, 375, 1280]) test(`real shell ${width}`, async ({ page }) => {
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort());
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/?offline=1');
  const nav = page.getByRole('combobox', { name: 'Explorer panel' });
  await nav.selectOption('evidence');
  await page.getByLabel('Illustrative evidence site').selectOption('st-johns');
  const shell = page.locator('#extension-shell');
  await expect(shell.locator('.evidence-card')).toHaveCount(4);
  await expect(shell).toContainText('Active valid time unavailable');
  // Exercise the shared component with a known fixture in the actual shell.
  await page.evaluate(async () => {
    const modelPath = '/src/extensions/evidence/model.ts';
    const componentPath = '/src/extensions/evidence/component.ts';
    const { exampleEvidence } = await import(modelPath);
    const { evidenceCard } = await import(componentPath);
    const container = document.querySelector('.evidence-card')!.parentElement!;
    container.replaceChildren(...exampleEvidence('st-johns', '2027-01-10T01:30:00Z', '2027-01-10T00:00:00Z').map(evidenceCard));
  });
  for (const state of ['simulated', 'computed', 'verified', 'unknown'])
    await expect(shell.locator(`.kit-status[data-evidence="${state}"]`)).toHaveCount(1);
  await expect(shell).toContainText('35 degrees');
  const summary = shell.locator('summary').first();
  await summary.focus(); await page.keyboard.press('Enter');
  await expect(shell.locator('details').first()).toHaveAttribute('open', '');
  await expect(shell).toContainText('America/St_Johns');
  await page.emulateMedia({ forcedColors: 'active', reducedMotion: 'reduce' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await nav.selectOption(''); await expect(shell.locator('.evidence-card')).toHaveCount(0);
  await nav.selectOption('evidence'); await expect(shell.locator('.evidence-card')).toHaveCount(4);
});

test('unsupported scenarios never use scenario A', async () => {
  for (const scenario of ['retained-m1', 'unknown']) {
    const response = await createEvidenceAdapter().load({
      scene: 'test', scenario, source: 'test', site: 'st-johns', target: 'jupiter',
      cutoff: '2027-01-10T00:00:00Z', validUTC: '2027-01-10T01:30:00Z', frameStatus: 'ready', generation: 1,
    }, new AbortController().signal);
    expect(response.data.slice(0, 3).every(r => r.value === null && r.missingReason === 'Selected scenario unsupported')).toBe(true);
  }
});
