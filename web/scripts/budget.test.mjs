// @vitest-environment node
// (the script runs under Node, not in a page)
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { copyFileSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { firstLoad } from "./budget.mjs";

// A copy of the script beside a built page holding one script of `bytes`, in a
// folder whose path has a space in it, as a laptop's often does.
function project(bytes) {
  const root = mkdtempSync(join(tmpdir(), "budget test "));
  mkdirSync(join(root, "scripts"));
  mkdirSync(join(root, "dist", "assets"), { recursive: true });
  copyFileSync(fileURLToPath(new URL("./budget.mjs", import.meta.url)), join(root, "scripts", "budget.mjs"));
  writeFileSync(join(root, "dist", "index.html"), '<script type="module" crossorigin src="/assets/index-a.js"></script>');
  writeFileSync(join(root, "dist", "assets", "index-a.js"), bytes);
  return join(root, "scripts", "budget.mjs");
}

describe("firstLoad", () => {
  it("counts the entry script and what it preloads, not what loads later", () => {
    const html = `<script type="module" crossorigin src="/assets/index-a.js"></script>
      <link rel="modulepreload" crossorigin href="/assets/react-b.js">
      <link rel="stylesheet" href="/assets/index-c.css">`;
    expect(firstLoad(html)).toEqual(["/assets/index-a.js", "/assets/react-b.js"]);
  });
});

describe("npm run budget", () => {
  it("measures the build, wherever the project is", () => {
    const out = execFileSync(process.execPath, [project("x".repeat(1000))], { encoding: "utf8" });
    expect(out).toContain("KB  first load, gzipped (budget 150 KB)");
  });

  it("fails a build over budget", () => {
    // Random bytes do not compress: 160 KB stays 160 KB gzipped.
    expect(() => execFileSync(process.execPath, [project(randomBytes(160 * 1024))], { stdio: "pipe" }))
      .toThrow(/over budget by/);
  });
});
