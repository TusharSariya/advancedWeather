import type { Extension } from "../api";
import { mountClock, type ProviderState } from "./model";
export default {
  id: "m3-clock",
  version: 1,
  activate() {
    const listener = (event: Event) => {
      const detail = (
        event as CustomEvent<{
          host: HTMLElement;
          onFrame: (state: ProviderState) => void;
          dispose?: () => void;
        }>
      ).detail;
      detail.dispose = mountClock(detail.host, detail.onFrame);
    };
    window.addEventListener("m3:mount-clock", listener);
    window.dispatchEvent(new Event("m3:clock-ready"));
    return () => window.removeEventListener("m3:mount-clock", listener);
  },
} satisfies Extension;
