import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CACHE_SIZE, clearData, invalidate, load, optimistic, useData } from "./useData";

afterEach(() => clearData());

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useData", () => {
  it("loads when the screen mounts", async () => {
    const { result } = renderHook(() => useData("k", async () => 42));
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data).toBe(42));
    expect(result.current.loading).toBe(false);
  });

  it("shares one request between screens asking for the same key", async () => {
    const fetcher = vi.fn(async () => "once");
    renderHook(() => useData("shared", fetcher));
    const { result } = renderHook(() => useData("shared", fetcher));
    await waitFor(() => expect(result.current.data).toBe("once"));
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("shows the cached result at once while a fresh one loads", async () => {
    await load("k", async () => "old");
    const next = deferred<string>();
    const { result } = renderHook(() => useData("k", () => next.promise));
    expect(result.current.data).toBe("old");
    expect(result.current.loading).toBe(true);
    await act(async () => next.resolve("new"));
    expect(result.current.data).toBe("new");
  });

  it("keeps the error, and the last good data, when a load fails", async () => {
    await load("k", async () => "good");
    const { result } = renderHook(() => useData("k", async () => {
      throw new Error("down");
    }));
    await waitFor(() => expect(result.current.error).toBeInstanceOf(Error));
    expect(result.current.data).toBe("good");
  });

  it("reloads a mounted screen when its data is invalidated after a save", async () => {
    let n = 0;
    const { result } = renderHook(() => useData("k", async () => ++n));
    await waitFor(() => expect(result.current.data).toBe(1));
    act(() => invalidate("k"));
    await waitFor(() => expect(result.current.data).toBe(2));
  });

  it("keeps showing the data while it reloads after a save, so a screen never blanks", async () => {
    let n = 0;
    const next = deferred<number>();
    const { result } = renderHook(() => useData("k", () => (++n === 1 ? Promise.resolve(1) : next.promise)));
    await waitFor(() => expect(result.current.data).toBe(1));
    act(() => invalidate("k"));
    expect(result.current.data).toBe(1);
    expect(result.current.loading).toBe(true);
    await act(async () => next.resolve(2));
    expect(result.current.data).toBe(2);
    expect(n).toBe(2);
  });

  it("reloads once more when a second save lands while the first reload is still out", async () => {
    const answers = [deferred<number>(), deferred<number>(), deferred<number>()];
    let loads = 0;
    const { result } = renderHook(() => useData("k", () => answers[loads++]!.promise));
    await act(async () => answers[0]!.resolve(1));
    expect(result.current.data).toBe(1);
    act(() => invalidate("k")); // the first save: a reload goes out
    act(() => invalidate("k")); // the second, before that reload lands
    expect(loads).toBe(3);
    await act(async () => answers[2]!.resolve(3));
    expect(result.current.data).toBe(3);
  });

  it("never lets a response from before a save overwrite one from after it", async () => {
    const before = deferred<string>();
    const after = deferred<string>();
    void load("k", () => before.promise);
    invalidate("k"); // a save landed while the first load was still out
    const latest = load("k", () => after.promise);
    await act(async () => {
      after.resolve("after the save");
      await latest;
    });
    await act(async () => {
      before.resolve("before the save");
      await before.promise;
    });
    const { result } = renderHook(() => useData("k", () => new Promise<string>(() => {})));
    expect(result.current.data).toBe("after the save");
  });

  it("keeps only the newest results", async () => {
    for (let i = 0; i <= CACHE_SIZE; i++) await load(`k${i}`, async () => i);
    const fetcher = vi.fn(async () => "again");
    renderHook(() => useData("k0", fetcher));
    expect(fetcher).toHaveBeenCalledTimes(1); // k0 was dropped: no cached value
  });
});

describe("optimistic", () => {
  it("shows a save at once and refreshes after it", async () => {
    await load("list", async () => ["a"]);
    const { result } = renderHook(() => useData<string[]>("list", async () => ["a", "b"]));
    const save = deferred<void>();
    let done!: Promise<void>;
    act(() => {
      done = optimistic<string[], void>("list", (list) => [...(list ?? []), "b"], () => save.promise);
    });
    expect(result.current.data).toEqual(["a", "b"]);
    await act(async () => {
      save.resolve();
      await done;
    });
    await waitFor(() => expect(result.current.data).toEqual(["a", "b"]));
  });

  it("is not undone by a load that was already out when the save began", async () => {
    await load("list", async () => ["a"]);
    const stale = deferred<string[]>();
    void load("list", () => stale.promise);
    const save = deferred<void>();
    const done = optimistic<string[], void>("list", (list) => [...(list ?? []), "b"], () => save.promise);
    await act(async () => {
      stale.resolve(["a"]);
      await stale.promise;
    });
    const { result } = renderHook(() => useData<string[]>("list", () => new Promise<string[]>(() => {})));
    expect(result.current.data).toEqual(["a", "b"]);
    save.resolve();
    await done;
  });

  it("leaves nothing loading when a save fails while a load was out", async () => {
    await load("list", async () => ["a"]);
    const out = deferred<string[]>();
    void load("list", () => out.promise);
    const save = deferred<void>();
    const done = optimistic<string[], void>("list", (list) => [...(list ?? []), "b"], () => save.promise);
    await act(async () => {
      out.resolve(["a"]);
      await out.promise;
    });
    save.reject(new Error("refused"));
    await expect(done).rejects.toThrow("refused");
    const fetcher = vi.fn(async () => ["a"]);
    const { result } = renderHook(() => useData<string[]>("list", fetcher));
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(result.current.data).toEqual(["a"]);
  });

  it("puts the old value back when the save fails", async () => {
    await load("list", async () => ["a"]);
    const { result } = renderHook(() => useData<string[]>("list", async () => ["a"]));
    await expect(act(() => optimistic<string[], void>("list", (list) => [...(list ?? []), "b"],
      async () => {
        throw new Error("refused");
      }))).rejects.toThrow("refused");
    expect(result.current.data).toEqual(["a"]);
  });
});

describe("clearData", () => {
  it("forgets everything, so the next person on this browser sees nothing of the last", async () => {
    await load("private", async () => "someone's notes");
    clearData();
    const next = deferred<string>();
    const { result } = renderHook(() => useData("private", () => next.promise));
    expect(result.current.data).toBeUndefined();
  });
});
