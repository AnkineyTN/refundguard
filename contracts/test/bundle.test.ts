import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ContractBundleError, bundleSchemas, toCodegenSchema } from "../scripts/bundle.js";
import { loadSchemaFiles, type JsonSchema, type SchemaFile } from "../scripts/schemas.js";

const contractsDir = join(import.meta.dirname, "..");
const realFiles = loadSchemaFiles(contractsDir);

function collectRefs(node: unknown, out: string[] = []): string[] {
  if (Array.isArray(node)) node.forEach((n) => collectRefs(n, out));
  else if (node && typeof node === "object") {
    for (const [k, v] of Object.entries(node)) {
      if (k === "$ref" && typeof v === "string") out.push(v);
      else collectRefs(v, out);
    }
  }
  return out;
}

function file(fileName: string, defs: Record<string, JsonSchema>, root: JsonSchema = {}): SchemaFile {
  return { fileName, schema: { $id: fileName, ...root, $defs: defs } };
}

const titled = (title: string, extra: JsonSchema = {}): JsonSchema => ({ title, type: "string", ...extra });

describe("bundleSchemas", () => {
  it("rewrites cross-file refs", () => {
    const bundle = bundleSchemas(realFiles);
    const refs = collectRefs(bundle);
    expect(refs.length).toBeGreaterThan(0);
    for (const ref of refs) expect(ref).toMatch(/^#\/\$defs\/[a-z0-9_]+$/);
    const defs = bundle.$defs as Record<string, unknown>;
    for (const ref of refs) expect(defs).toHaveProperty(ref.slice("#/$defs/".length));
    expect(Object.keys(defs)).toEqual([...Object.keys(defs)].sort());
    expect(bundle.title).toBe("RefundGuardContracts");
  });

  it("throws on duplicate def name across files", () => {
    const files = [file("a.schema.json", { x: titled("X") }), file("b.schema.json", { x: titled("X2") })];
    expect(() => bundleSchemas(files)).toThrow(ContractBundleError);
    expect(() => bundleSchemas(files)).toThrow(/a\.schema\.json.*b\.schema\.json|b\.schema\.json.*a\.schema\.json/);
  });

  it("throws on unknown def", () => {
    const files = [file("a.schema.json", { x: titled("X", { $ref: "common.schema.json#/$defs/nope" }) })];
    expect(() => bundleSchemas(files)).toThrow(ContractBundleError);
  });

  it("throws on non-local ref", () => {
    const files = [file("a.schema.json", { x: titled("X", { $ref: "https://x/y.json" }) })];
    expect(() => bundleSchemas(files)).toThrow(ContractBundleError);
  });

  it("throws when a def has no title", () => {
    const files = [file("a.schema.json", { x: { type: "string" } })];
    expect(() => bundleSchemas(files)).toThrow(/title/);
    const ok = [file("a.schema.json", { r: { "x-validation-only": true, type: "object" } })];
    expect(() => bundleSchemas(ok)).not.toThrow();
  });

  it("throws when $id != fileName", () => {
    const bad: SchemaFile = { fileName: "a.schema.json", schema: { $id: "b.schema.json", $defs: { x: titled("X") } } };
    expect(() => bundleSchemas([bad])).toThrow(ContractBundleError);
  });
});

describe("toCodegenSchema", () => {
  it("codegen schema has no validation-only defs or dangling refs", () => {
    const bundle = bundleSchemas(realFiles);
    const codegen = toCodegenSchema(bundle);
    const defs = codegen.$defs as Record<string, JsonSchema>;
    for (const [name, def] of Object.entries(defs)) {
      expect(def["x-validation-only"], name).toBeUndefined();
      expect(def.title, name).toBeTypeOf("string");
    }
    for (const rule of [
      "classification_item_rule",
      "challenge_beats_rule",
      "verdict_signals_rule",
      "verdict_hard_rules_rule",
    ]) {
      expect(defs).not.toHaveProperty(rule);
    }
    for (const ref of collectRefs(codegen)) expect(defs).toHaveProperty(ref.slice("#/$defs/".length));
    expect(defs.challenge).not.toHaveProperty("allOf");
    expect(defs.classification_item).not.toHaveProperty("allOf");
    expect(defs.verdict).not.toHaveProperty("allOf");
    // the input bundle is not mutated
    expect(bundle.$defs).toHaveProperty("challenge_beats_rule");
  });
});
