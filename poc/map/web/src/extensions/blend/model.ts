import { FieldsClient, type Field, type Scenario } from "../fields/client";
import type { Raster } from "../cloud/raster";
export const ids = ["cloud_total", "fog", "wind"] as const;
export type BlendId = (typeof ids)[number];
export type BlendState = Record<BlendId, { visible: boolean; opacity: number }>;
export const resetBlend = (): BlendState => ({
  cloud_total: { visible: true, opacity: 0.5 },
  fog: { visible: true, opacity: 0.65 },
  wind: { visible: true, opacity: 0.75 },
});
/** Bounded warm cache; only completed reads retained, 24 slices (~7.5 MiB). */
export class BlendCache {
  private values = new Map<string, Raster>();
  constructor(private client = new FieldsClient()) {}
  async get(
    scenario: Scenario,
    frame: number,
    field: Field,
    signal: AbortSignal,
  ) {
    const key = `${scenario}/${frame}/${field}`;
    const cached = this.values.get(key);
    if (cached) {
      this.values.delete(key);
      this.values.set(key, cached);
      return cached;
    }
    const value = await this.client.raster(scenario, frame, field, 0, signal);
    if (!signal.aborted) {
      this.values.set(key, value);
      while (this.values.size > 24)
        this.values.delete(this.values.keys().next().value!);
    }
    return value;
  }
  clear() {
    this.values.clear();
  }
}
