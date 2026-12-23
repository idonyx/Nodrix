export default {
  testDir: "./web",
  testMatch: "*.spec.ts",
  testIgnore: "saas.spec.ts",
  outputDir: "./data/browser-results",
  use: {baseURL:"http://127.0.0.1:5197", channel:"msedge"},
  expect: {timeout:10000},
  webServer: {
    cwd:".",
    command:"python -B -m uvicorn browser_server:app --app-dir tests/e2e --host 127.0.0.1 --port 5197",
    port:5197
  }
};
