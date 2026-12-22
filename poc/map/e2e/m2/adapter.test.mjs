import { test } from "node:test";
import assert from "node:assert/strict";
import { LatestRequest } from "../../web/src/extensions/api.ts";
const selection = {
  scene: "newfoundland-evening-v1",
  scenario: "A",
  source: "local-alternate",
  site: "st-johns",
  target: "jupiter",
  cutoff: "2027-01-10T00:00:00Z",
  validUTC: "2027-01-10T03:30:00Z",
  generation: 1,
  frameStatus: "ready",
};
// Explicit local input. Zero is a valid cloud percentage; null is missing evidence.
const fixtures = {
  zero: { cloud_total: 0, unit: "%", status: "ready" },
  missing: {
    cloud_total: null,
    unit: "%",
    status: "unknown",
    reason: "Withheld local sample",
  },
};
const adapter = (key, version = 1) => ({
  id: "local-cloud-fixture",
  async load(s) {
    return { version, selection: s, data: fixtures[key] };
  },
});
test("alternate cloud adapter preserves zero, missing and rejects incompatible envelope", async () => {
  const request = new LatestRequest();
  let displayed = null;
  const commit = (data) => {
    displayed = data;
  };
  await request.load(adapter("zero"), selection, commit);
  assert.deepEqual(displayed, fixtures.zero);
  // Consumers clear the previous value before awaiting a replacement.
  displayed = null;
  await request.load(adapter("missing"), selection, commit);
  assert.equal(displayed.cloud_total, null);
  assert.equal(displayed.status, "unknown");
  displayed = null;
  await assert.rejects(
    request.load(adapter("zero", 2), selection, commit),
    /Unsupported version/,
  );
  assert.equal(displayed, null);
  let release;
  const slow = {
    id: "late-cloud",
    load: (s) =>
      new Promise((resolve) => {
        release = () =>
          resolve({ version: 1, selection: s, data: fixtures.zero });
      }),
  };
  const pending = request.load(slow, selection, commit);
  await request.load(
    adapter("missing"),
    { ...selection, generation: 2, validUTC: "2027-01-10T03:45:00Z" },
    commit,
  );
  release();
  assert.equal(await pending, false);
  assert.deepEqual(displayed, fixtures.missing);
  request.dispose();
});
