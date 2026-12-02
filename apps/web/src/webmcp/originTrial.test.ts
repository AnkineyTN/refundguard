import { afterEach, describe, expect, it } from "vitest";
import { injectOriginTrial } from "./originTrial";

const metas = () => document.head.querySelectorAll('meta[http-equiv="origin-trial"]');
afterEach(() => metas().forEach((m) => m.remove()));

describe("injectOriginTrial", () => {
  it("adds the meta tag when there is a token", () => {
    injectOriginTrial("tok-123");
    expect(metas()).toHaveLength(1);
    expect(metas()[0]!.getAttribute("content")).toBe("tok-123");
  });

  it.each([undefined, "", "   "])("adds nothing for %j", (token) => {
    injectOriginTrial(token);
    expect(metas()).toHaveLength(0);
  });

  it("does not add the same token twice", () => {
    injectOriginTrial("tok-123");
    injectOriginTrial("tok-123");
    expect(metas()).toHaveLength(1);
  });
});
