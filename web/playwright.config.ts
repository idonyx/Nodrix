import { defineConfig } from "@playwright/test";
const production = !!process.env.TEST_BUILD;
const baseURL = production ? "http://127.0.0.1:5188" : "http://127.0.0.1:5187";
export default defineConfig({
  use: { baseURL, channel: "msedge" },
  webServer: [
    {
      command:
        "python -B -m uvicorn test_server:app --host 127.0.0.1 --port 5188",
      env: { LOCALAPPDATA: process.cwd() + "/test-results/platform" },
      port: 5188,
    },
    ...(production
      ? []
      : [
          {
            env: { WORKFLOW_API: "http://127.0.0.1:5188" },
            command: "npm run dev -- --host 127.0.0.1 --port 5187 --strictPort",
            url: baseURL,
          },
        ]),
  ],
  expect: { timeout: 10000 },
});
