import type { Extension } from "../api";
export default {
  id: "labdemo",
  version: 1,
  activate(context) {
    if (
      !import.meta.env.DEV ||
      new URLSearchParams(location.search).get("offline") !== "1" ||
      new URLSearchParams(location.search).get("lab") !== "1"
    )
      return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    void import("./panel")
      .then(({ register }) => {
        if (!disposed) cleanup = register(context);
      })
      .catch(context.report);
    return () => {
      disposed = true;
      cleanup?.();
    };
  },
} satisfies Extension;
