import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { bundleSchemas, toCodegenSchema } from "../scripts/bundle.js";
import { loadSchemaFiles, type JsonSchema } from "../scripts/schemas.js";

const contractsDir = join(import.meta.dirname, "..");
const generatedTs = join(contractsDir, "generated", "index.ts");

describe("generated/index.ts", () => {
  it("exports exactly one type per titled def", () => {
    expect(existsSync(generatedTs), "run `pnpm contracts:gen`").toBe(true);
    const source = readFileSync(generatedTs, "utf8");
    const exported = new Set([...source.matchAll(/^export (?:interface|type) (\w+)/gm)].map((m) => m[1]));
    const codegen = toCodegenSchema(bundleSchemas(loadSchemaFiles(contractsDir)));
    const titles = Object.values(codegen.$defs as Record<string, JsonSchema>).map((d) => d.title as string);
    expect([...exported].sort()).toEqual(["RefundGuardContracts", ...titles].sort());
  });
});
