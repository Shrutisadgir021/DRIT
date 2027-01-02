import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `vite build --mode demo` (npm run build:demo) builds the read-only recorded demo into
// docs/demo/ for GitHub Pages. See tools/record_demo.py. Normal builds are unchanged.
export default defineConfig(({ mode }) => {
  const demo = mode === "demo";
  return {
    plugins: [react()],
    ...(demo && {
      base: "./",
      publicDir: "demo-public",
      define: { "import.meta.env.VITE_DEMO": JSON.stringify("1") },
      build: { outDir: "../docs/demo", emptyOutDir: true },
    }),
    server: {
      port: 5173,
      proxy: {
        "/api": "http://127.0.0.1:8000",
        "/metrics": "http://127.0.0.1:8000",
        "/docs": "http://127.0.0.1:8000",
        "/openapi.json": "http://127.0.0.1:8000",
      },
    },
  };
});
