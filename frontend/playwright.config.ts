import { defineConfig, devices } from '@playwright/test'

/**
 * End-to-end tests run against the real stack started with `make start`
 * (FastAPI + Vite + local Ollama). The AI uses the real model, so timeouts are generous.
 */
const channel = process.env.PW_CHANNEL ?? 'chrome'

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  expect: { timeout: 90_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  // Uses the locally installed Google Chrome by default (no browser download needed).
  // Set PW_CHANNEL="" to use Playwright's bundled Chromium after `npx playwright install chromium`.
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], channel: channel || undefined } },
    { name: 'mobile', use: { ...devices['Pixel 7'], channel: channel || undefined }, testMatch: /navigation\.spec\.ts/ },
  ],
  webServer: {
    command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort',
    url: 'http://localhost:5173',
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
