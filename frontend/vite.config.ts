import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The SPA and the API share one origin (ADR-0006): in development Vite proxies API paths to the backend.
const apiOrigin = process.env["IOTN_API_ORIGIN"] ?? "http://127.0.0.1:18000";
const devPort = Number(process.env["IOTN_HOST_FRONTEND_PORT"] ?? "15173");
const proxied = { target: apiOrigin, changeOrigin: false };

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1", // loopback only, like every other local service (D-25 C-25.2)
    port: devPort,
    strictPort: true,
    proxy: { "/readyz": proxied, "/healthz": proxied, "/api": proxied },
  },
  preview: { host: "127.0.0.1", port: devPort, strictPort: true },
  build: { sourcemap: true },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
  },
});
