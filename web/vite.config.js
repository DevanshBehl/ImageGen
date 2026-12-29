import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The host's content policy forbids inline data, so keep assets as files.
  build: { assetsInlineLimit: 0 },
});
