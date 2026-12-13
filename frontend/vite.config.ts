import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server forwards /api/* to the Flask backend, so the browser talks to one origin.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:5000", changeOrigin: true } },
  },
  build: { chunkSizeWarningLimit: 2500 }, // Plotly + Three.js make one large bundle; fine for a local app
  test: { environment: "jsdom", globals: true },
});
