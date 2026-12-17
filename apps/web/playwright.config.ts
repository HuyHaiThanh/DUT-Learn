import { defineConfig } from '@playwright/test';
import globalSetup from './e2e/global-setup';

// Validate before any API startup side effects; discovery never starts servers.
if (!process.argv.includes('--list')) globalSetup();

export default defineConfig({
  testDir: './e2e', testMatch: '*.e2e.ts',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: false, workers: 1, retries: 0, timeout: 120_000,
  expect: { timeout: 15_000 },
  outputDir: 'test-results/browser',
  reporter: [['list'], ['html', { open: 'never' }]],
  use: { baseURL: 'http://127.0.0.1:5180', channel: 'msedge',
    trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1280, height: 800 } } },
    { name: 'mobile', use: { viewport: { width: 360, height: 740 } } },
  ],
  webServer: [
    { command: 'python e2e/fake_llm.py', url: 'http://127.0.0.1:11500/v1/models', reuseExistingServer: false },
    // API log (access lines + exceptions with request id) goes to test-results/api.log.
    { command: 'uv run uvicorn app.main:app --host 127.0.0.1 --port 8100 --log-config ../../apps/web/e2e/api-log.json',
      cwd: '../../services/api',
      url: 'http://127.0.0.1:8100/api/health', timeout: 180_000, reuseExistingServer: false },
    // A production build served by `vite preview` (which reuses server.proxy): editing the
    // sources during a run cannot hot-reload the page and abort a request mid-test.
    { command: 'npx vite build --outDir dist-e2e --emptyOutDir --logLevel warn && npx vite preview --outDir dist-e2e --host 127.0.0.1 --port 5180 --strictPort',
      url: 'http://127.0.0.1:5180', timeout: 180_000,
      env: { DUT_API_PROXY: 'http://127.0.0.1:8100' }, reuseExistingServer: false },
  ],
});
