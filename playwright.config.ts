import { defineConfig, devices } from '@playwright/test';

const backendPort = 18000;
const frontendPort = 15173;
const backend = `http://127.0.0.1:${backendPort}`;
const frontend = `http://127.0.0.1:${frontendPort}`;

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 15_000,
  use: { baseURL: frontend },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `uv run --locked --package counterspec-backend --no-dev uvicorn counterspec_backend.api.main:create_app --factory --host 127.0.0.1 --port ${backendPort}`,
      env: { COUNTERSPEC_CORS_ORIGINS: frontend },
      url: `${backend}/health`,
      timeout: 45_000,
      reuseExistingServer: false,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
    {
      command: `npm run dev --workspace apps/frontend -- --port ${frontendPort}`,
      env: { VITE_BACKEND_URL: backend },
      url: frontend,
      timeout: 45_000,
      reuseExistingServer: false,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
  ],
});
