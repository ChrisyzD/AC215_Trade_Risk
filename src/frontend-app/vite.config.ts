/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // Port 3000 matches ALLOWED_ORIGINS in .env.example and the compose service.
  server: { port: 3000, host: true },
  preview: { port: 3000 },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.test.{ts,tsx}"],
    css: false,
    // `npm run coverage`: line coverage of every source file (tests excluded), reported in CI's summary
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.d.ts"],
      reporter: ["text-summary", "json-summary"],
    },
  },
});
