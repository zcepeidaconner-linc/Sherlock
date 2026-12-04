// A PAGE LEFT OPEN ACROSS A DEPLOY
// Screens load on demand, each from a file named by a hash of its contents. A
// deploy replaces those files, so a page opened before it asks for a screen
// file that no longer exists, and the import fails. Vite reports that as
// `vite:preloadError` (main.tsx); reloading picks up the new version.
//
// Once: the time of the reload is kept for the tab, and a second failure within
// WINDOW_MS shows the screen's error instead, so a network that is down does
// not reload forever. A browser that keeps nothing for the tab never reloads.
export const RELOAD_KEY = "app.staleChunkReloadAt";
export const WINDOW_MS = 10_000;

export function shouldReload(storage: Storage | null, now: number, windowMs = WINDOW_MS): boolean {
  if (!storage) return false;
  try {
    const last = Number(storage.getItem(RELOAD_KEY)) || 0;
    if (now - last < windowMs) return false;
    storage.setItem(RELOAD_KEY, String(now));
    return true;
  } catch {
    return false;
  }
}

// When main.tsx reloads, it prevents the error and Vite resolves the import to
// nothing; waiting instead keeps the loading state up until the page goes.
export function screenOrWait<T>(module: T | undefined): T | Promise<T> {
  return module ?? new Promise<T>(() => {});
}
