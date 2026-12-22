import type { Frame, Renderer, Ticket } from "./index";
/** Controllable renderer: prepare never reveals; tests choose completion order. */
export class RendererDouble implements Renderer {
  readonly instance = {};
  visible: Ticket | null = null;
  pending: {
    frame: Frame;
    ticket: Ticket;
    resolve: (ticket: Ticket) => void;
    reject: (error: Error) => void;
  }[] = [];
  hide() {
    this.visible = null;
  }
  prepare(frame: Frame, ticket: Ticket): Promise<Ticket> {
    return new Promise((resolve, reject) =>
      this.pending.push({ frame, ticket, resolve, reject }),
    );
  }
  reveal(ticket: Ticket) {
    this.visible = ticket;
  }
}
