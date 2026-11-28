import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { bundleSchemas, ContractBundleError, toCodegenSchema } from "../scripts/bundle.js";
import { loadOpenApi, resolveOpenApi } from "../scripts/openapi.js";
import { defLocations, loadSchemaFiles } from "../scripts/schemas.js";

const dir = join(import.meta.dirname, "..");
const files = loadSchemaFiles(dir);
const codegen = toCodegenSchema(bundleSchemas(files));
const owners = defLocations(files);
const spec = loadOpenApi(join(dir, "bff.openapi.yaml"));

function refs(node: unknown, out: string[] = []): string[] {
  if (Array.isArray(node)) node.forEach((n) => refs(n, out));
  else if (node && typeof node === "object")
    for (const [k, v] of Object.entries(node)) k === "$ref" && typeof v === "string" ? out.push(v) : refs(v, out);
  return out;
}

describe("bff.openapi.yaml", () => {
  it("resolves to a spec with only local component refs that all exist", () => {
    const resolved = resolveOpenApi(spec, codegen, owners) as { components: { schemas: Record<string, unknown>; responses: Record<string, unknown>; parameters: Record<string, unknown> } };
    for (const ref of refs(resolved)) {
      const [, kind, name] = /^#\/components\/(schemas|responses|parameters)\/(\w+)$/.exec(ref) ?? [];
      expect(kind, ref).toBeDefined();
      expect(resolved.components[kind as "schemas"][name!], ref).toBeDefined();
    }
  });

  it("embeds contract-owned objects by $ref, not by copy", () => {
    const all = refs(spec);
    expect(all).toContain("./verdict.schema.json#/$defs/verdict");
    expect(all).toContain("./common.schema.json#/$defs/step_params");
  });

  it("rejects a ref naming the wrong file", () => {
    const bad = { paths: {}, components: { schemas: { X: { $ref: "./verdict.schema.json#/$defs/step_params" } } } };
    expect(() => resolveOpenApi(bad, codegen, owners)).toThrow(ContractBundleError);
  });

  it("every operation has an operationId and an error response", () => {
    const paths = spec.paths as Record<string, Record<string, { operationId?: string; responses: Record<string, unknown> }>>;
    for (const [path, ops] of Object.entries(paths))
      for (const [method, op] of Object.entries(ops)) {
        expect(op.operationId, `${method} ${path}`).toBeTruthy();
        expect(op.responses.default, `${method} ${path}`).toBeDefined();
      }
  });
});
