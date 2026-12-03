import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The page tests run their own back end on another port (set by playwright.config.ts).
declare const process: { env: Record<string, string | undefined> };
const apiPort = process.env.NSA_API_PORT ?? "8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The private settings file (.env) sits in the project folder, one level above this one.
  envDir: "..",
  // A second dev server in the same folder needs its own cache folder (the page tests run one with no token).
  cacheDir: process.env.NSA_VITE_CACHE ?? "node_modules/.vite",
  server: {
    port: 5173,
    proxy: { "/api": `http://127.0.0.1:${apiPort}` },
  },
});
