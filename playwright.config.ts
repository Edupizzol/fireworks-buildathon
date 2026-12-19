import { defineConfig, devices } from '@playwright/test';

const backendPort = 18000;
const frontendPort = 15173;
const backend = `http://127.0.0.1:${backendPort}`;
const frontend = `http://127.0.0.1:${frontendPort}`;

const live = process.env.COUNTERSPEC_WORKFLOW_LIVE === '1';
if (live && !['COUNTERSPEC_INFERENCE_API_KEY', 'COUNTERSPEC_INFERENCE_MODEL'].every(key => process.env[key]?.trim())) {
  throw new Error('Live workflow requires COUNTERSPEC_INFERENCE_API_KEY and COUNTERSPEC_INFERENCE_MODEL. No fixture substitution.');
}
const noInference = { COUNTERSPEC_INFERENCE_API_KEY: '', COUNTERSPEC_INFERENCE_MODEL: '', COUNTERSPEC_INFERENCE_BASE_URL: '' };
const app = live ? 'counterspec_backend.api.main:create_app' : '--app-dir tests/e2e workflow_app:create_workflow_app';

export default defineConfig({
  ...(live ? { testMatch: 'workflow.spec.ts', workers: 1 } : {}),
  testDir: './tests/e2e',
  timeout: 15_000,
  use: { baseURL: frontend },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `uv run --locked --package counterspec-backend uvicorn ${app} --factory --host 127.0.0.1 --port ${backendPort}`,
      env: {
        COUNTERSPEC_CORS_ORIGINS: frontend,
        ...(live ? {} : noInference),
      },
      url: `${backend}/health`,
      timeout: 45_000,
      reuseExistingServer: false,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
    {
      command: `npm run dev --workspace apps/frontend -- --port ${frontendPort}`,
      env: { ...noInference, VITE_BACKEND_URL: backend },
      url: frontend,
      timeout: 45_000,
      reuseExistingServer: false,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
  ],
});
