import { describe, expect, it } from "vitest";
import { normalizePhone } from "./phone";

describe("normalizePhone", () => {
  it.each([
    ["+84 912 345 678", "0912345678"],
    ["84912345678", "0912345678"],
    ["0912.345.678", "0912345678"],
    ["0912-345-678", "0912345678"],
  ])("%s → %s", (raw, out) => expect(normalizePhone(raw)).toBe(out));

  it.each(["091234567", "1912345678", "09123456789", "abc"])("%s → null", (raw) => expect(normalizePhone(raw)).toBeNull());
});
