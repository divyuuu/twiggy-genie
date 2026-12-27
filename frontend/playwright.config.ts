/**
 * The whole app in a real browser, against a local backend with a scripted model (no Claude API).
 * Start that backend first: python -m tests.browser_server (see the README).
 */
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 4,
  timeout: 45_000,
  use: { baseURL: "http://localhost:3000", screenshot: "only-on-failure" },
  webServer: {
    command: "npm run build && npm start",
    url: "http://localhost:3000",
    timeout: 120_000,
    reuseExistingServer: true,
  },
  projects: [
    {
      name: "phone",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 360, height: 740 },
        isMobile: true,
        hasTouch: true,
      },
    },
    { name: "laptop", use: { ...devices["Desktop Chrome"], viewport: { width: 1366, height: 768 } } },
  ],
});
