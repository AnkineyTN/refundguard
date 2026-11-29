import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/errors";
import { routeForError } from "./errorRoute";

describe("routeForError", () => {
  it("session_complete during capture finishes instead of erroring", () => {
    expect(routeForError(new ApiError(409, "session_complete", "x"))).toBe("done");
  });
  it.each([
    ["session_moved", "moved"],
    ["session_expired", "expired"],
    ["unauthenticated", "other"],
  ] as const)("%s → %s", (code, out) => expect(routeForError(new ApiError(409, code, "x"))).toBe(out));
  it("other errors stay on the page", () => expect(routeForError(new ApiError(500, "internal_error", "x"))).toBeNull());
});
