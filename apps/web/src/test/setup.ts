import "@testing-library/jest-dom/vitest";
import "fake-indexeddb/auto";
import { configure } from "@testing-library/react";

// findBy/waitFor wait 3 s instead of 1 s: some tests flaked on a busy machine running files in parallel.
configure({ asyncUtilTimeout: 3000 });
