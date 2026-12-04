import { afterEach, describe, expect, it, vi } from "vitest";

import { saveFile } from "./download";

afterEach(() => vi.useRealTimers());

describe("saveFile", () => {
  it("clicks a download link for the file once, then lets the URL go", () => {
    vi.useFakeTimers();
    const create = vi.fn(() => "blob:http://localhost/file-1");
    const revoke = vi.fn();
    // jsdom has no object URLs.
    URL.createObjectURL = create;
    URL.revokeObjectURL = revoke;
    const clicked: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push(this);
    });

    saveFile(new Blob(["id,title"]), "notes.csv");

    expect(clicked).toHaveLength(1);
    expect(clicked[0]!.download).toBe("notes.csv");
    expect(clicked[0]!.href).toBe("blob:http://localhost/file-1");
    expect(document.querySelector("a[download]")).toBeNull();     // the link is gone again
    vi.runAllTimers();
    expect(revoke).toHaveBeenCalledWith("blob:http://localhost/file-1");
  });
});
