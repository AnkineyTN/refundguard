import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { bundleSchemas } from "../scripts/bundle.js";
import { createAjv, defLocations, loadSchemaFiles } from "../scripts/schemas.js";

const contractsDir = join(import.meta.dirname, "..");
const examplesDir = join(contractsDir, "examples");

const files = loadSchemaFiles(contractsDir);
const locations = defLocations(files);
const ajv = createAjv(files.map((f) => f.schema));

function listExamples(kind: "valid" | "invalid"): string[] {
  return readdirSync(join(examplesDir, kind))
    .filter((f) => f.endsWith(".json"))
    .sort();
}

function defOf(fileName: string): string {
  return fileName.split(".")[0]!;
}

function readExample(kind: "valid" | "invalid", fileName: string): unknown {
  return JSON.parse(readFileSync(join(examplesDir, kind, fileName), "utf8"));
}

function validate(def: string, data: unknown): { ok: boolean; errors: string } {
  const schemaFile = locations.get(def);
  if (!schemaFile) throw new Error(`unknown def ${def}`);
  const validator = ajv.getSchema(`${schemaFile}#/$defs/${def}`);
  if (!validator) throw new Error(`no validator for ${schemaFile}#/$defs/${def}`);
  const ok = validator(data) as boolean;
  return { ok, errors: ajv.errorsText(validator.errors) };
}

const validExamples = listExamples("valid");
const invalidExamples = listExamples("invalid");

describe("per-file schemas", () => {
  it("every example targets a known def", () => {
    expect(validExamples.length).toBeGreaterThan(0);
    expect(invalidExamples.length).toBeGreaterThan(0);
    for (const f of [...validExamples, ...invalidExamples]) {
      expect(locations.has(defOf(f)), f).toBe(true);
    }
  });

  describe.each(validExamples)("valid/%s", (fileName) => {
    it("is valid", () => {
      const { ok, errors } = validate(defOf(fileName), readExample("valid", fileName));
      expect(ok, errors).toBe(true);
    });
  });

  describe.each(invalidExamples)("invalid/%s", (fileName) => {
    it("is rejected", () => {
      const { ok } = validate(defOf(fileName), readExample("invalid", fileName));
      expect(ok).toBe(false);
    });
  });
});

describe("bundled schema", () => {
  const bundle = bundleSchemas(files);
  const bundleAjv = createAjv([bundle]);

  function validateBundled(def: string, data: unknown): { ok: boolean; errors: string } {
    const validator = bundleAjv.getSchema(`bundle.schema.json#/$defs/${def}`);
    if (!validator) throw new Error(`no bundled validator for ${def}`);
    const ok = validator(data) as boolean;
    return { ok, errors: bundleAjv.errorsText(validator.errors) };
  }

  describe.each(validExamples)("valid/%s", (fileName) => {
    it("is valid", () => {
      const { ok, errors } = validateBundled(defOf(fileName), readExample("valid", fileName));
      expect(ok, errors).toBe(true);
    });
  });

  describe.each(invalidExamples)("invalid/%s", (fileName) => {
    it("is rejected", () => {
      const { ok } = validateBundled(defOf(fileName), readExample("invalid", fileName));
      expect(ok).toBe(false);
    });
  });
});
