import type { createBasemap } from "../map";
import type { mountControls } from "../controls";
export type Cleanup = () => void;
export interface Selection {
  scene: string;
  scenario: string;
  source: string;
  site: string | null;
  target: string | null;
  cutoff: string;
  validUTC: string | null;
  frameStatus: string;
  generation: number;
}
export interface Envelope<T> {
  version: 1;
  selection: Selection;
  data: T;
}
export interface Adapter<T> {
  id: string;
  load(
    selection: Readonly<Selection>,
    signal: AbortSignal,
  ): Promise<Envelope<T>>;
}
export function validateEnvelope<T>(
  value: Envelope<T>,
  selection: Selection,
): T {
  if (
    value.version !== 1 ||
    Object.keys(selection).some(
      (key) =>
        value.selection?.[key as keyof Selection] !==
        selection[key as keyof Selection],
    )
  )
    throw Error("Unsupported version or mismatched selection");
  return value.data;
}
export class LatestRequest {
  private controller?: AbortController;
  private generation = 0;
  async load<T>(
    adapter: Adapter<T>,
    selection: Selection,
    commit: (data: T) => void,
  ) {
    this.controller?.abort();
    const controller = (this.controller = new AbortController());
    const generation = ++this.generation;
    let result: Envelope<T>;
    try {
      result = await adapter.load({ ...selection }, controller.signal);
    } catch (error) {
      if (generation !== this.generation || controller.signal.aborted)
        return false;
      throw error;
    }
    if (generation !== this.generation || controller.signal.aborted)
      return false;
    commit(validateEnvelope(result, selection));
    return true;
  }
  dispose() {
    this.generation++;
    this.controller?.abort();
  }
}
export interface Panel {
  id: string;
  title: string;
  group?: string;
  mount(host: HTMLElement): Cleanup | void;
}
export interface Layer {
  id: string;
  title: string;
  mount(context: ExtensionContext): Cleanup | void;
}
export interface ExtensionContext {
  app: HTMLElement;
  basemap: ReturnType<typeof createBasemap>;
  controls: ReturnType<typeof mountControls>;
  getSelection(): Readonly<Selection>;
  select(patch: Partial<Omit<Selection, "generation">>): void;
  subscribe(listener: (selection: Readonly<Selection>) => void): Cleanup;
  panel(panel: Panel): Cleanup;
  layer(layer: Layer): Cleanup;
  onCleanup(cleanup: Cleanup): void;
  report(error: unknown): void;
  openPanel(id: string): void;
}
export interface Extension {
  id: string;
  version: 1;
  activate(context: ExtensionContext): Cleanup | void;
}
