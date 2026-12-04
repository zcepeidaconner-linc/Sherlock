// Loading data for a screen (spec section 4).
//
//   const { data, error, loading, reload } = useData("notes", () => listNotes());
//
// - Loads when the screen mounts, and again whenever the key's data is cleared.
// - Two screens asking for the same key at once share one request.
// - Keeps the last CACHE_SIZE results, so moving back to a screen shows its
//   data at once while a fresh copy loads.
// - After a save, invalidate(key) marks the result stale: mounted screens
//   reload, showing what they had until the fresh copy arrives.
// - optimistic(key, update, save) shows a save before the server confirms it,
//   and puts the old value back if the save fails.
// - clearData() forgets everything: on sign-out, so the next person on this
//   browser never sees the last one's data.
// - A response is kept only while its request is still the key's latest: one
//   that was out when the key was invalidated, updated or cleared is dropped,
//   so data from before a save never replaces data from after it.
import { useCallback, useEffect, useRef, useSyncExternalStore } from "react";

export const CACHE_SIZE = 50;

type Entry = {
  value?: unknown;
  hasValue: boolean;
  error?: unknown;
  promise?: Promise<unknown>;
  stale?: boolean;
};

const EMPTY: Entry = { hasValue: false };
const cache = new Map<string, Entry>();
const listeners = new Map<string, Set<() => void>>();

function put(key: string, entry: Entry): void {
  cache.delete(key); // Map order is recency: re-inserting makes it the newest
  cache.set(key, entry);
  while (cache.size > CACHE_SIZE) {
    const oldest = cache.keys().next().value;
    if (oldest === undefined) break;
    cache.delete(oldest);
  }
}

function notify(key: string): void {
  listeners.get(key)?.forEach((listener) => listener());
}

export function load<T>(key: string, fetcher: () => Promise<T>): Promise<T> {
  const current = cache.get(key) ?? EMPTY;
  if (current.promise) return current.promise as Promise<T>;
  const promise: Promise<T> = fetcher().then(
    (value) => {
      if (cache.get(key)?.promise !== promise) return value; // superseded
      put(key, { value, hasValue: true });
      notify(key);
      return value;
    },
    (error: unknown) => {
      const latest = cache.get(key);
      if (latest?.promise !== promise) throw error; // superseded
      put(key, { value: latest.value, hasValue: latest.hasValue, error });
      notify(key);
      throw error;
    },
  );
  put(key, { ...current, error: undefined, promise });
  notify(key);
  return promise;
}

export function invalidate(key: string): void {
  const entry = cache.get(key);
  if (!entry) return;
  // The value stays, to show while the screen reloads; the load that was out
  // is dropped, since it may have started before the save.
  put(key, { value: entry.value, hasValue: entry.hasValue, error: entry.error, stale: true });
  notify(key);
}

export function clearData(): void {
  const keys = [...cache.keys()];
  cache.clear();
  keys.forEach(notify);
}

export async function optimistic<T, R>(
  key: string,
  update: (current: T | undefined) => T,
  save: () => Promise<R>,
): Promise<R> {
  const before = cache.get(key);
  put(key, { value: update(before?.value as T | undefined), hasValue: true });
  notify(key);
  try {
    const result = await save();
    invalidate(key);
    return result;
  } catch (error) {
    // The value from before the save, without the load that was then out: it
    // has finished, and putting it back would leave the key loading forever.
    if (before) put(key, { value: before.value, hasValue: before.hasValue, error: before.error });
    else cache.delete(key);
    notify(key);
    throw error;
  }
}

export function useData<T>(
  key: string,
  fetcher: () => Promise<T>,
): { data: T | undefined; error: unknown; loading: boolean; reload: () => void } {
  const subscribe = useCallback(
    (listener: () => void) => {
      const set = listeners.get(key) ?? new Set();
      set.add(listener);
      listeners.set(key, set);
      return () => {
        set.delete(listener);
        if (!set.size) listeners.delete(key);
      };
    },
    [key],
  );
  const entry = useSyncExternalStore(subscribe, () => cache.get(key) ?? EMPTY);
  // The fetcher is a new function on every render; the key names the data.
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });
  const reload = useCallback(() => {
    load(key, () => fetcherRef.current()).catch(() => {}); // the error is in the entry
  }, [key]);
  // Revalidate when the screen mounts, and whenever the key's data is
  // invalidated or cleared while it is on screen.
  useEffect(() => {
    if (!cache.get(key)?.promise) reload();
  }, [key, reload]);
  // Keyed on the entry itself, which every invalidate() replaces: a second
  // save while the first reload is out reloads again.
  useEffect(() => {
    if ((entry === EMPTY || entry.stale === true) && !cache.get(key)?.promise) reload();
  }, [key, entry, reload]);
  return {
    data: entry.value as T | undefined,
    error: entry.error,
    loading: Boolean(entry.promise),
    reload,
  };
}
