import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The browser only talks to its own origin; Vite forwards /api to FastAPI (no CORS needed in dev).
// Override the target with FINAI_API=http://127.0.0.1:PORT (shell env or web/.env).
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, ".", "FINAI_").FINAI_API || "http://127.0.0.1:8000";
  const proxy = { "/api": { target, changeOrigin: true } };
  return { plugins: [react()], server: { port: 5173, host: "127.0.0.1", proxy }, preview: { port: 4173, host: "127.0.0.1", proxy } };
});
