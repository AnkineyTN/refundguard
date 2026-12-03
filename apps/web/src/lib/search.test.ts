import { describe, expect, it } from "vitest";
import { foldVi, matchOrderCode, matchProductName, normalizeOrderQuery } from "./search";

describe("normalizeOrderQuery", () => {
  it("removes every whitespace and lower-cases", () => {
    expect(normalizeOrderQuery("dh cfu")).toBe("dhcfu");
    expect(normalizeOrderQuery("  DH \t CFU  ")).toBe("dhcfu");
    expect(normalizeOrderQuery("")).toBe("");
    expect(normalizeOrderQuery("   ")).toBe("");
  });
});

describe("matchOrderCode", () => {
  it("matches a part of the code, ignoring case, spaces and the hyphen", () => {
    expect(matchOrderCode("DH-CFUPXU", "dh cfu")).toBe(true);
    expect(matchOrderCode("DH-CFUPXU", "cfupxu")).toBe(true);
    expect(matchOrderCode("DH-CFUPXU", "DH-CFU")).toBe(true);
    expect(matchOrderCode("DH-CFUPXU", "pxu")).toBe(true);
    expect(matchOrderCode("DH-CFUPXU", "zzz")).toBe(false);
    expect(matchOrderCode("DH-CFUPXU", "cfu pxuu")).toBe(false);
  });
  it("an empty query matches everything", () => {
    expect(matchOrderCode("DH-CFUPXU", "")).toBe(true);
    expect(matchOrderCode("DH-CFUPXU", "   ")).toBe(true);
  });
});

describe("foldVi", () => {
  it("lower-cases, drops accents, turns đ and Đ into d and merges whitespace", () => {
    expect(foldVi("Chén sứ")).toBe("chen su");
    expect(foldVi("BÌNH  nước")).toBe("binh nuoc");
    expect(foldVi("Đĩa đẹp")).toBe("dia dep");
    expect(foldVi("  Ấm\tchén \n")).toBe("am chen");
    expect(foldVi("")).toBe("");
  });
  it("also folds accents written as combining marks", () => {
    expect(foldVi("Chén")).toBe("chen");
  });
});

describe("matchProductName", () => {
  it("matches a part of the name without accents or case", () => {
    expect(matchProductName("Chén sứ", "chen su")).toBe(true);
    expect(matchProductName("Chén sứ", "CHEN")).toBe(true);
    expect(matchProductName("Bình nước", "BINH")).toBe(true);
    expect(matchProductName("Đĩa gốm", "dia")).toBe(true);
    expect(matchProductName("Chén sứ", "bát")).toBe(false);
  });
  it("an empty query matches everything", () => {
    expect(matchProductName("Chén sứ", "")).toBe(true);
    expect(matchProductName("Chén sứ", "  ")).toBe(true);
  });
});
