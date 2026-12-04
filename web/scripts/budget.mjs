// The JavaScript the sign-in screen needs must stay within BUDGET_KB, gzipped
// (spec section 4). That is the entry script dist/index.html loads and every
// module it preloads; screens, the router, Sentry and PostHog load later and
// are outside it.
//
//   npm run build && npm run budget
import { readFileSync, realpathSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

export const BUDGET_KB = 150;

export function firstLoad(html) {
  const files = [];
  for (const [, src] of html.matchAll(/<script[^>]+type="module"[^>]+src="([^"]+)"/g)) files.push(src);
  for (const [, href] of html.matchAll(/<link[^>]+rel="modulepreload"[^>]+href="([^"]+)"/g)) files.push(href);
  return [...new Set(files)];
}

export function measure(dist) {
  const files = firstLoad(readFileSync(join(dist, "index.html"), "utf8"));
  return files.map((file) => ({
    file,
    kb: gzipSync(readFileSync(join(dist, file.replace(/^\//, "")))).length / 1024,
  }));
}

// Run as a script, not imported by its test. Node names this module by its real
// path, as a URL: compare like with like, or a project reached through a
// symlink, or with a space in its path, would skip the check and pass.
if (import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  const sizes = measure(fileURLToPath(new URL("../dist", import.meta.url)));
  const total = sizes.reduce((sum, { kb }) => sum + kb, 0);
  for (const { file, kb } of sizes) console.log(`${kb.toFixed(1).padStart(7)} KB  ${file}`);
  console.log(`${total.toFixed(1).padStart(7)} KB  first load, gzipped (budget ${BUDGET_KB} KB)`);
  if (total > BUDGET_KB) {
    console.error(`The sign-in screen's JavaScript is over budget by ${(total - BUDGET_KB).toFixed(1)} KB.`);
    process.exit(1);
  }
}
