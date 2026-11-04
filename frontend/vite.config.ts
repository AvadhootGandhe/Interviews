import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// /api is proxied to the FastAPI backend, so the browser never needs CORS in dev.
// Backend on another port? Run: API_PROXY=http://127.0.0.1:8001 npm run dev
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", ""); // also picks up shell variables
  return {
    plugins: [react()],
    server: { port: 5173, proxy: { "/api": env.API_PROXY || "http://127.0.0.1:8000" } },
  };
});
