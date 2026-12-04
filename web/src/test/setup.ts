// Runs before every test file: the DOM matchers, and a clean page after each
// test (Testing Library cleans up by itself only when test globals are on).
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());
