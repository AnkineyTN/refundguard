import { describe, expect, it } from "vitest";
import { shortId, splitAnswer } from "./linkify";

const A = "01KB35R2M8X4C6V9B1N3P5Q7S9";
const B = "01KB2Y3J4K5M6N7P8Q9R0S1T2V";

describe("splitAnswer", () => {
  it("turns a cited id into a request part and keeps the text around it", () => {
    expect(splitAnswer(`Xem mã yêu cầu ${A}, điểm 22.`, [A])).toEqual([
      { kind: "text", text: "Xem mã yêu cầu " },
      { kind: "request", text: A, id: A },
      { kind: "text", text: ", điểm 22." },
    ]);
  });

  it("handles several ids, repeated ids and ids at the very start or end", () => {
    const parts = splitAnswer(`${A} rồi ${B} rồi ${A}`, [A, B, A]);
    expect(parts.filter((p) => p.kind === "request").map((p) => p.text)).toEqual([A, B, A]);
    expect(parts.map((p) => p.text).join("")).toBe(`${A} rồi ${B} rồi ${A}`);
  });

  it("an id the server did not cite stays plain text", () => {
    const parts = splitAnswer(`Hai mã ${A} và ${B}`, [A]);
    expect(parts.filter((p) => p.kind === "request").map((p) => p.text)).toEqual([A]);
    expect(parts.map((p) => p.text).join("")).toContain(B);
  });

  it("does not cut an id out of a longer run of letters and digits", () => {
    expect(splitAnswer(`X${A}Y và ${A}0`, [A]).some((p) => p.kind === "request")).toBe(false);
  });

  it("no cited ids: one text part, whatever the text holds", () => {
    expect(splitAnswer("Không có yêu cầu nào.", [])).toEqual([{ kind: "text", text: "Không có yêu cầu nào." }]);
  });

  it("markup, scripts and regex characters in the text stay text", () => {
    const evil = `<script>alert(1)</script> <img src=x onerror=alert(2)> **đậm** [link](javascript:alert(3)) ${A} .*+?^\${}()|[]\\`;
    const parts = splitAnswer(evil, [A]);
    expect(parts.map((p) => p.text).join("")).toBe(evil);
    expect(parts.filter((p) => p.kind === "request")).toHaveLength(1);
  });

  it("an id with regex characters in it cannot match more than itself", () => {
    expect(splitAnswer("abc xyz", [".*"]).every((p) => p.kind === "text")).toBe(true);
  });
});

describe("shortId", () => {
  it("is the last 8 characters", () => {
    expect(shortId(A)).toBe("N3P5Q7S9");
    expect(shortId(A)).toHaveLength(8);
    expect(A.endsWith(shortId(A))).toBe(true);
  });
});
