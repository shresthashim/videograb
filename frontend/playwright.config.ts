import { defineConfig, devices } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const baseURL = 'http://127.0.0.1:18765'

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  use: { baseURL, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `${process.env.VIDEOGRAB_TEST_PYTHON ?? '.venv/bin/python'} -m backend.tests.e2e_server`,
    cwd: root,
    url: baseURL + '/api/v1/limits',
    timeout: 30_000,
    reuseExistingServer: false,
  },
})
