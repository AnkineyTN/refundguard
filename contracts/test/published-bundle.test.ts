import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Ajv2020 } from "ajv/dist/2020.js";
import addFormatsModule from "ajv-formats";
import { describe, expect, it } from "vitest";

// What a consumer (BFF) does with @refundguard/contracts/bundle.schema.json, per docs/04 §3:
// a plain Ajv2020 with `strictTuples: false` plus ajv-formats — no project helpers.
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
    const challenge = ajv.getSchema("bundle.schema.json#/$defs/challenge");
    expect(challenge).toBeDefined();
    expect(challenge!(read("examples/valid/challenge.docs.json"))).toBe(true);
    expect(challenge!(read("examples/invalid/challenge.first-step-not-code.json"))).toBe(false);
  });
});
