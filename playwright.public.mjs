export default {
  testDir: "./web",
  testMatch: "saas.spec.ts",
  outputDir: "./data/browser-public-results",
  use: { baseURL: "http://127.0.0.1:5198", channel: "msedge" },
  expect: { timeout: 10000 },
  webServer: {
    cwd: ".",
    command:
      "python -B -m uvicorn public_server:app --app-dir web --host 127.0.0.1 --port 5198",
    port: 5198,
  },
};
