import { defineConfig } from "vite";
export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: 49297,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:50297" },
  },
});
