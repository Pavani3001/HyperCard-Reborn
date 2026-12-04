import { defineConfig } from "@playwright/test";

// Expects the backend (:8000) and the frontend (:3000) to be running. See README "Browser test".
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.UI_URL ?? "http://localhost:3000", screenshot: "only-on-failure", viewport: { width: 1360, height: 900 } },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
