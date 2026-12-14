import { defineConfig, devices } from '@playwright/test';
import { randomBytes, randomUUID } from 'node:crypto';
import path from 'node:path';

const root = path.resolve(__dirname, '..');
const python = process.env.PYTHON ?? path.join(
  root, '.venv', ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python']));

// Set once in the main process; worker processes inherit these values.
process.env.QA_EXECUTION_ID ||= `run_qa_${randomUUID().replace(/-/g, '')}`;
process.env.DEMO_PASSWORD_ACME ||= randomBytes(18).toString('base64url');
process.env.DEMO_PASSWORD_GLOBEX ||= randomBytes(18).toString('base64url');

const port = Number(process.env.QA_PORT ?? 8765);
const baseURL = `http://127.0.0.1:${port}`;
const telemetryDir = path.resolve(root, process.env.TELEMETRY_DIR ?? 'data/raw');

export default defineConfig({
  testDir: './tests',
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never' }], ['./telemetry-reporter.ts', { telemetryDir }]],
  use: { baseURL, trace: 'retain-on-failure' },
  projects: [
    { name: 'api', testDir: './tests/api' },
    { name: 'chromium', testDir: './tests/browser', use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: {
    command: `"${python}" -m reference_app`,
    cwd: root,
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
    env: { PORT: String(port), TELEMETRY_DIR: telemetryDir, RATE_LIMIT_PER_MINUTE: '60' },
  },
});
