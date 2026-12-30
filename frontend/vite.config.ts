import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    // Fonts stay files: the CSP (font-src 'self') blocks inlined data: fonts.
    assetsInlineLimit: (file) => (/\.woff2?$/.test(file) ? false : undefined),
  },
  server: {
    port: 3000,
    strictPort: true,
    proxy: {
      "/api": "http://web:8000",
      "/health": "http://web:8000",
      "/docs": "http://web:8000",
      "/openapi.json": "http://web:8000",
    },
  },
});
