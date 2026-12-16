import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` on a laptop: the page calls /api/…, which Vite passes to the API given in
// UC3_API_URL (e.g. the Azure API address, or http://localhost:8000 for a local API).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: process.env.UC3_API_URL || "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
