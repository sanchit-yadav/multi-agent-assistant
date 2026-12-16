import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";

const staticSrc = path.resolve(".next/static");
const staticDst = path.resolve(".next/standalone/.next/static");
if (fs.existsSync(staticSrc)) {
  fs.cpSync(staticSrc, staticDst, { recursive: true, force: true });
}

const port = process.env.E2E_PORT || "3100";
const child = spawn(process.execPath, [".next/standalone/server.js"], {
  stdio: "inherit",
  env: { ...process.env, PORT: port, HOSTNAME: "127.0.0.1" },
});

const stop = (sig) => {
  if (!child.killed) child.kill(sig);
};
process.on("SIGINT", () => stop("SIGINT"));
process.on("SIGTERM", () => stop("SIGTERM"));

child.on("exit", (code) => {
  process.exit(code ?? 0);
});
