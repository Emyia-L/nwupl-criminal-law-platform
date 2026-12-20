import { defineConfig } from '@playwright/test';
import { existsSync } from 'node:fs';

if (existsSync('.env')) process.loadEnvFile('.env');
const baseURL = `http://127.0.0.1:${process.env.WEB_PORT || 5173}`;

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  timeout: 30000,
  reporter: 'list',
  use: { baseURL, headless: true, viewport: { width: 1440, height: 1050 }, trace: 'retain-on-failure' },
  webServer: {
    command: 'npm run dev',
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    timeout: 120000,
  },
});
