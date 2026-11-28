import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Ajv2020 } from "ajv/dist/2020.js";
import addFormatsModule from "ajv-formats";
import { describe, expect, it } from "vitest";

// What a runtime consumer does with @refundguard/contracts/bundle.schema.json:
// a plain Ajv2020 with `strictTuples: false` plus ajv-formats, no project helpers.
type AddFormats = (ajv: Ajv2020) => Ajv2020;
const interop = addFormatsModule as unknown as AddFormats & { default?: AddFormats };
const addFormats: AddFormats = interop.default ?? interop;

const contractsDir = join(import.meta.dirname, "..");
const read = (p: string): unknown => JSON.parse(readFileSync(join(contractsDir, p), "utf8"));

describe("published generated/bundle.schema.json", () => {
  it("loads in a plain Ajv2020 and enforces validation-only rules", () => {
    const ajv = new Ajv2020({ strictTuples: false });
    addFormats(ajv);
    ajv.addSchema(read("generated/bundle.schema.json") as object);
    const verdict = ajv.getSchema("bundle.schema.json#/$defs/verdict");
    expect(verdict).toBeDefined();
    expect(verdict!(read("examples/valid/verdict.trusted.json"))).toBe(true);
    expect(verdict!(read("examples/invalid/verdict.trusted-with-challenge-failed.json"))).toBe(false);
  });
});
