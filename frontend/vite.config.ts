import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Calls to /api/... are forwarded to FastAPI on port 8000, so the browser never hits CORS.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
