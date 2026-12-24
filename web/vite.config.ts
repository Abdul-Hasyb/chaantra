import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
  // the display face travels inside the stylesheet, so an update never leaves it behind
  build: { outDir: "dist", assetsInlineLimit: (f) => (f.includes("bricolage") ? true : undefined), chunkSizeWarningLimit: 1500 },
});
