import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { startMonitoring } from "./lib/monitoring";
import { shouldReload } from "./lib/staleChunk";
import "./styles/global.css";

// A page opened before a deploy asks for screen files the deploy replaced
// (lib/staleChunk.ts): reload into the new version, once.
function tabStorage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

window.addEventListener("vite:preloadError", (event) => {
  if (shouldReload(tabStorage(), Date.now())) {
    event.preventDefault();
    window.location.reload();
  }
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// Sentry loads after the first screen is up (lib/monitoring.ts).
void startMonitoring();
