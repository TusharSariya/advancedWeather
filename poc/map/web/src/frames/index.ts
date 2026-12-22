import contract from "./contract.json" with { type: "json" };
export type Manifest = typeof contract;
export interface Frame {
  readonly scene: string;
  readonly index: number;
  readonly validTime: string;
  readonly decisionTime: string;
  readonly cloud: readonly number[];
  readonly fog: readonly number[];
}
export interface Ticket {
  readonly scene: string;
  readonly index: number;
  readonly generation: number;
  readonly map: object;
}
/** prepare must keep overlays hidden; reveal commits both planes atomically. */
export interface Renderer {
  readonly instance: object;
  hide(): void;
  prepare(frame: Frame, ticket: Ticket): Promise<Ticket>;
  reveal(ticket: Ticket): void;
}
export interface Clock {
  set(fn: () => void, ms: number): unknown;
  clear(id: unknown): void;
}
export interface State {
  requestedIndex: number;
  displayed: Frame | null;
  generation: number;
  playing: boolean;
  status:
    | "loading"
    | "rendering"
    | "ready"
    | "data-error"
    | "render-error"
    | "disposed";
  weatherVisible: boolean;
}
const clock: Clock = {
  set: (fn, ms) => setTimeout(fn, ms),
  clear: (id) => clearTimeout(id as number),
};
function canonical(v: unknown): string {
  if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
  if (v && typeof v === "object")
    return (
      "{" +
      Object.keys(v)
        .sort()
        .map(
          (k) =>
            JSON.stringify(k) +
            ":" +
            canonical((v as Record<string, unknown>)[k]),
        )
        .join(",") +
      "}"
    );
  return JSON.stringify(v);
}
export function validateManifest(value: unknown): Manifest {
  if (canonical(value) !== canonical(contract))
    throw Error("Unsupported or malformed scene manifest");
  return structuredClone(contract);
}
export function localTime(frame: Frame): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/St_Johns",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(frame.validTime));
}
export class FrameController {
  private manifest: Manifest;
  private renderer: Renderer | null = null;
  private listeners = new Set<(state: Readonly<State>) => void>();
  private cache = new Map<number, Frame>();
  private flights = new Map<
    number,
    { abort: AbortController; promise: Promise<Frame> }
  >();
  private timer: unknown;
  private playback: unknown;
  private dead = false;
  private current: State = {
    requestedIndex: 6,
    displayed: null,
    generation: 0,
    playing: false,
    status: "loading",
    weatherVisible: false,
  };
  private fetcher: typeof fetch;
  private clock: Clock;
  private deadline: number;
  constructor(
    manifest: unknown,
    options: { fetch?: typeof fetch; clock?: Clock; deadlineMs?: number } = {},
  ) {
    this.manifest = validateManifest(manifest);
    this.fetcher = options.fetch ?? globalThis.fetch.bind(globalThis);
    this.clock = options.clock ?? clock;
    this.deadline = options.deadlineMs ?? 10000;
  }
  get state(): Readonly<State> {
    return Object.freeze({ ...this.current });
  }
  get cachedIndices(): readonly number[] {
    return [...this.cache.keys()];
  }
  subscribe(fn: (state: Readonly<State>) => void): () => void {
    this.listeners.add(fn);
    fn(this.state);
    return () => {
      this.listeners.delete(fn);
    };
  }
  private emit() {
    for (const fn of this.listeners) fn(this.state);
  }
  private hide() {
    this.renderer?.hide();
    this.current.weatherVisible = false;
  }
  private cancel() {
    this.current.generation++;
    this.clock.clear(this.timer);
    this.clock.clear(this.playback);
    this.hide();
  }
  private abortAll() {
    for (const f of this.flights.values()) f.abort.abort();
    this.flights.clear();
  }
  setScene(manifest: unknown) {
    if (this.dead) return;
    const checked = validateManifest(manifest);
    this.pause();
    this.cancel();
    this.abortAll();
    this.cache.clear();
    this.manifest = checked;
    this.current.displayed = null;
    this.seek(6);
  }
  setRenderer(renderer: Renderer | null) {
    if (this.dead) return;
    this.hide();
    this.renderer = renderer;
    if (!this.dead) this.seek(this.current.requestedIndex);
  }
  seek(index: number) {
    if (this.dead) return;
    if (!Number.isInteger(index) || index < 0 || index > 18)
      throw RangeError("Frame index");
    this.cancel();
    const generation = this.current.generation;
    for (const [i, f] of this.flights)
      if (i !== index) {
        f.abort.abort();
        this.flights.delete(i);
      }
    for (const i of this.cache.keys())
      if (Math.abs(i - index) > 1) this.cache.delete(i);
    this.current.requestedIndex = index;
    this.current.status = "loading";
    this.emit();
    this.timer = this.clock.set(
      () => this.fail(generation, "data-error"),
      this.deadline,
    );
    void this.load(index, false).then(
      (frame) => {
        if (!this.active(generation)) return;
        this.clock.clear(this.timer);
        this.hide();
        this.current.displayed = frame;
        this.render(frame, generation);
      },
      () => this.fail(generation, "data-error"),
    );
  }
  private active(g: number) {
    return !this.dead && this.current.generation === g;
  }
  private fail(g: number, status: "data-error" | "render-error") {
    if (!this.active(g)) return;
    this.pause();
    this.cancel();
    this.abortAll();
    this.current.status = status;
    if (status === "data-error") this.current.displayed = null;
    this.emit();
  }
  private render(frame: Frame, generation: number) {
    const renderer = this.renderer;
    if (!renderer) {
      this.ready(generation);
      return;
    }
    const ticket = Object.freeze({
      scene: frame.scene,
      index: frame.index,
      generation,
      map: renderer.instance,
    });
    this.current.status = "rendering";
    this.emit();
    this.timer = this.clock.set(
      () => this.fail(generation, "render-error"),
      this.deadline,
    );
    void Promise.resolve()
      .then(() =>
        this.active(generation)
          ? renderer.prepare(frame, ticket)
          : Promise.reject(Error("Stale render")),
      )
      .then((ack) => {
        if (!this.active(generation)) return;
        if (
          ack.scene !== ticket.scene ||
          ack.index !== ticket.index ||
          ack.generation !== generation ||
          ack.map !== ticket.map ||
          this.renderer !== renderer
        )
          throw Error("Invalid render acknowledgement");
        renderer.reveal(ticket);
        this.current.weatherVisible = true;
        this.ready(generation);
      })
      .catch(() => this.fail(generation, "render-error"));
  }
  private ready(g: number) {
    if (!this.active(g)) return;
    this.clock.clear(this.timer);
    this.current.status = "ready";
    this.emit();
    const index = this.current.requestedIndex;
    for (const i of [index - 1, index + 1])
      if (i >= 0 && i <= 18) void this.load(i, true).catch(() => {});
    this.schedule();
  }
  private load(index: number, background: boolean): Promise<Frame> {
    const cached = this.cache.get(index);
    if (cached) return Promise.resolve(cached);
    const existing = this.flights.get(index);
    if (existing) return existing.promise;
    const entry = this.manifest.frames[index],
      scene = this.manifest.scene_id;
    const abort = new AbortController();
    const promise = (async () => {
      if (entry.url !== `/api/v1/scenes/${scene}/frames/${index}`)
        throw Error("Invalid URL");
      const response = await this.fetcher(entry.url, {
        signal: abort.signal,
        redirect: "error",
        priority: background ? "low" : "high",
      });
      if (
        !response.ok ||
        response.headers.get("content-type") !== "application/octet-stream" ||
        response.headers.get("X-Scene-Id") !== scene ||
        response.headers.get("X-Frame-Index") !== String(index) ||
        response.headers.get("X-Valid-UTC") !== entry.valid_utc
      )
        throw Error("Invalid frame headers");
      const buffer = await response.arrayBuffer(),
        bytes = new Uint8Array(buffer);
      if (bytes.length !== entry.byte_count) throw Error("Invalid length");
      for (let i = 0; i < bytes.length; i++)
        if (bytes[i] !== 255 && bytes[i] > (i < 65536 ? 100 : 1))
          throw Error("Invalid channel value");
      const digest = [
        ...new Uint8Array(await crypto.subtle.digest("SHA-256", buffer)),
      ]
        .map((v) => v.toString(16).padStart(2, "0"))
        .join("");
      if (digest !== entry.sha256) throw Error("Digest mismatch");
      const frame = Object.freeze({
        scene,
        index,
        validTime: entry.valid_utc,
        decisionTime: this.manifest.decision_utc,
        cloud: Object.freeze(Array.from(bytes.slice(0, 65536))),
        fog: Object.freeze(Array.from(bytes.slice(65536))),
      });
      if (
        !abort.signal.aborted &&
        !this.dead &&
        Math.abs(index - this.current.requestedIndex) <= 1
      ) {
        this.cache.set(index, frame);
        while (this.cache.size > 3)
          this.cache.delete(this.cache.keys().next().value!);
      }
      return frame;
    })();
    this.flights.set(index, { abort, promise });
    void promise
      .finally(() => {
        if (this.flights.get(index)?.promise === promise)
          this.flights.delete(index);
      })
      .catch(() => {});
    return promise;
  }
  step(delta: number) {
    this.seek(Math.max(0, Math.min(18, this.current.requestedIndex + delta)));
  }
  retry() {
    if (this.dead) return;
    this.abortAll();
    this.seek(this.current.requestedIndex);
  }
  play() {
    if (this.dead || this.current.status.endsWith("error")) return;
    this.current.playing = true;
    this.emit();
    this.schedule();
  }
  pause() {
    if (this.dead) return;
    this.clock.clear(this.playback);
    this.current.playing = false;
    this.emit();
  }
  private schedule() {
    this.clock.clear(this.playback);
    if (!this.current.playing || this.current.status !== "ready") return;
    if (this.current.requestedIndex === 18) {
      this.pause();
      return;
    }
    this.playback = this.clock.set(() => this.step(1), 1000);
  }
  dispose() {
    if (this.dead) return;
    this.pause();
    this.cancel();
    this.abortAll();
    this.cache.clear();
    this.dead = true;
    this.current.displayed = null;
    this.current.status = "disposed";
    this.emit();
    this.listeners.clear();
  }
}
