import { describe, expect, it } from "vitest";

import { RELOAD_KEY, screenOrWait, shouldReload, WINDOW_MS } from "./staleChunk";

function memoryStorage(): Storage {
  const data = new Map<string, string>();
  return {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
    clear: () => data.clear(),
    key: () => null,
    get length() {
      return data.size;
    },
  };
}

describe("shouldReload", () => {
  it("reloads once, then not again within the window", () => {
    const storage = memoryStorage();
    expect(shouldReload(storage, 1_000_000)).toBe(true);
    expect(storage.getItem(RELOAD_KEY)).toBe("1000000");
    expect(shouldReload(storage, 1_000_000 + WINDOW_MS - 1)).toBe(false);
    expect(shouldReload(storage, 1_000_000 + WINDOW_MS)).toBe(true);
  });

  it("never reloads without somewhere to remember it", () => {
    expect(shouldReload(null, 1)).toBe(false);
    const broken = { ...memoryStorage(), getItem: () => { throw new Error("blocked"); } } as Storage;
    expect(shouldReload(broken, 1)).toBe(false);
  });
});

describe("screenOrWait", () => {
  it("passes a module through, and waits forever for none", async () => {
    expect(screenOrWait({ default: 1 })).toEqual({ default: 1 });
    const result = await Promise.race([screenOrWait(undefined), Promise.resolve("still waiting")]);
    expect(result).toBe("still waiting");
  });
});
