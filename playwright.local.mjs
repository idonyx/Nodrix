export default {
  testDir: "./web",
  testMatch: "editor.spec.ts",
  outputDir: "./data/browser-results",
  use: {baseURL:"http://127.0.0.1:5197", channel:"msedge"},
  expect: {timeout:10000},
  webServer: {
    cwd:"./data/browser",
    command:"python -B -m uvicorn test_server:app --app-dir ../../web --host 127.0.0.1 --port 5197",
    port:5197
  }
};

