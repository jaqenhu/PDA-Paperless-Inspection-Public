import { defineConfig } from "vite";
export default defineConfig({
  build: {
    rollupOptions: {
      onwarn(warning, warn) {
        // Ignore use-client directives in bundled modules and report other warnings.
        if (warning.code === "MODULE_LEVEL_DIRECTIVE" && warning.message.includes("use client")) return;
        warn(warning);
      },
      output: {
        manualChunks(id) {
          if (/node_modules\/(react|react-dom|scheduler)\//.test(id)) return "react";
          if (id.includes("node_modules/")) return "ui";
        }
      }
    }
  },
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8126" } },
});
