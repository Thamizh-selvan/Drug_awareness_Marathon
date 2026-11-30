import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  testMatch: ['public-site.spec.js', 'admin.spec.js'],
  workers: 1,
  timeout: 45000,
  use: { baseURL: process.env.PREVIEW_URL || 'http://127.0.0.1:8787', headless: true },
});