import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { Ajv2020 } from "ajv/dist/2020.js";
import addFormatsModule from "ajv-formats";

export type JsonSchema = Record<string, unknown>;

export interface SchemaFile {
  fileName: string;
  schema: JsonSchema;
}

// ajv-formats ships CJS; under NodeNext the default import may be the module namespace.
type AddFormats = (ajv: Ajv2020) => Ajv2020;
const addFormatsInterop = addFormatsModule as unknown as AddFormats & { default?: AddFormats };
const addFormats: AddFormats = addFormatsInterop.default ?? addFormatsInterop;

/** Reads every `*.schema.json` in `dir`, sorted by file name. */
export function loadSchemaFiles(dir: string): SchemaFile[] {
  return readdirSync(dir)
    .filter((f) => f.endsWith(".schema.json"))
    .sort()
    .map((fileName) => ({
      fileName,
      schema: JSON.parse(readFileSync(join(dir, fileName), "utf8")) as JsonSchema,
    }));
}

/** Strict 2020-12 validator with formats, aware of the `x-validation-only` annotation. */
export function createAjv(schemas: JsonSchema[]): Ajv2020 {
  // strictTuples/strictRequired are off: the validation-only rules constrain only a prefix
  // of `steps` and require `params` keys declared in another subschema, by design.
  const ajv = new Ajv2020({ strict: true, strictTuples: false, strictRequired: false, allErrors: true });
  addFormats(ajv);
  ajv.addKeyword({ keyword: "x-validation-only", schemaType: "boolean" });
  for (const schema of schemas) ajv.addSchema(schema);
  return ajv;
}

/** Maps each `$defs` key to the schema file that declares it. */
export function defLocations(files: SchemaFile[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const { fileName, schema } of files) {
    const defs = (schema.$defs ?? {}) as Record<string, unknown>;
    for (const name of Object.keys(defs)) map.set(name, fileName);
  }
  return map;
}
