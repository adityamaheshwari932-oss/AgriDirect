import fs from "node:fs";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const repoRoot = path.resolve(process.cwd(), "..");
const venvPythonWin = path.join(repoRoot, "backend", ".venv", "Scripts", "python.exe");
const pythonExecutable = fs.existsSync(venvPythonWin)
  ? `"${venvPythonWin}"`
  : process.env.CI
    ? "python"
    : "python";

const chromePathWin = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const useLocalChrome =
  process.platform === "win32" && !process.env.CI && fs.existsSync(chromePathWin);

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:5174",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: useLocalChrome
        ? { ...devices["Desktop Chrome"], channel: "chrome" }
        : { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: `${pythonExecutable} e2e/run_e2e_backend.py`,
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: false,
      timeout: 30_000,
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      command: "npm run dev -- --host 127.0.0.1",
      url: "http://127.0.0.1:5174",
      reuseExistingServer: false,
      timeout: 30_000,
      stdout: "pipe",
      stderr: "pipe",
    },
  ],
});
