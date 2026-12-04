// The front end's build, dev server and tests (spec section 4).
import { sentryVitePlugin } from "@sentry/vite-plugin";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Source maps go to Sentry, never to the browser. With SENTRY_AUTH_TOKEN set
// (the production image's build), the build writes hidden source maps, the
// plugin uploads them, then deletes them, so dist/ ships without a .map file.
// Without the token no maps are made at all.
const uploadSourceMaps = Boolean(process.env.SENTRY_AUTH_TOKEN);

export default defineConfig({
  // One .env, at the repo root, read by the API and by this build. Vite gives
  // the page only the names that start with VITE_.
  envDir: "..",
  plugins: [
    react(),
    ...(uploadSourceMaps
      ? [sentryVitePlugin({
          org: process.env.SENTRY_ORG,
          project: process.env.SENTRY_PROJECT,
          authToken: process.env.SENTRY_AUTH_TOKEN,
          telemetry: false,
          release: { name: process.env.VITE_SENTRY_RELEASE || undefined },
          sourcemaps: { filesToDeleteAfterUpload: ["./dist/**/*.map"] },
        })]
      : []),
  ],
  server: {
    // 127.0.0.1, not "localhost": on macOS that name resolves to IPv6 first,
    // and the API and the browser then miss each other.
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    // The API on the page's own origin, as in production: no CORS here either.
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
  build: {
    sourcemap: uploadSourceMaps ? "hidden" : false,
    rolldownOptions: {
      output: {
        // Third-party code in chunks of its own, so a deploy that changes only
        // the app's code leaves them cached in the browser.
        codeSplitting: {
          groups: [
            // Vite's helper for loading a screen on demand, which the entry
            // needs: on its own, so it never drags a vendor chunk in with it.
            { name: "preload", test: /preload-helper/ },
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
            { name: "router", test: /node_modules[\\/]react-router[\\/]/ },
            { name: "supabase", test: /node_modules[\\/]@supabase[\\/]/ },
            { name: "sentry", test: /node_modules[\\/]@sentry[\\/]/ },
          ],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.mjs"],
    restoreMocks: true,
    // afterEach hooks in the order they were added: the page cleanup in
    // src/test/setup.ts unmounts every screen before a test file's own hooks
    // clear the data under it, so no screen reloads into the next test.
    sequence: { hooks: "list" },
  },
});
