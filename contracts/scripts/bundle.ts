import type { JsonSchema, SchemaFile } from "./schemas.js";

export class ContractBundleError extends Error {
  override name = "ContractBundleError";
}

const REF_PATTERN = /^(?:[a-z0-9-]+\.schema\.json)?#\/\$defs\/([a-z0-9_]+)$/;
const LOCAL_PREFIX = "#/$defs/";

function isObject(v: unknown): v is JsonSchema {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isValidationOnly(def: unknown): boolean {
  return isObject(def) && def["x-validation-only"] === true;
}

/** Deep-copies `node`, applying `fn` to every `$ref` string. */
function mapRefs(node: unknown, fn: (ref: string) => string): unknown {
  if (Array.isArray(node)) return node.map((n) => mapRefs(n, fn));
  if (!isObject(node)) return node;
  const out: JsonSchema = {};
  for (const [k, v] of Object.entries(node)) {
    out[k] = k === "$ref" && typeof v === "string" ? fn(v) : mapRefs(v, fn);
  }
  return out;
}

/**
 * Merges all schema files into one schema whose `$defs` hold every def and whose
 * `$ref`s are all local (`#/$defs/<name>`). Def names must be globally unique.
 */
export function bundleSchemas(files: SchemaFile[]): JsonSchema {
  const owners = new Map<string, string>();
  const rawDefs = new Map<string, unknown>();

  for (const { fileName, schema } of files) {
    if (schema.$id !== fileName) {
      throw new ContractBundleError(`${fileName}: $id is ${JSON.stringify(schema.$id)}, expected "${fileName}"`);
    }
    const defs = isObject(schema.$defs) ? schema.$defs : {};
    for (const [name, def] of Object.entries(defs)) {
      const owner = owners.get(name);
      if (owner) throw new ContractBundleError(`def "${name}" is declared in both ${owner} and ${fileName}`);
      if (!isValidationOnly(def) && !(isObject(def) && typeof def.title === "string")) {
        throw new ContractBundleError(`${fileName}#/$defs/${name} has no title`);
      }
      owners.set(name, fileName);
      rawDefs.set(name, def);
    }
  }

  const rewrite = (fileName: string) => (ref: string) => {
    const match = REF_PATTERN.exec(ref);
    if (!match) throw new ContractBundleError(`${fileName}: unsupported $ref "${ref}"`);
    const name = match[1]!;
    if (!owners.has(name)) throw new ContractBundleError(`${fileName}: $ref "${ref}" points to an unknown def`);
    return `${LOCAL_PREFIX}${name}`;
  };

  const $defs: JsonSchema = {};
  for (const name of [...rawDefs.keys()].sort()) {
    $defs[name] = mapRefs(rawDefs.get(name), rewrite(owners.get(name)!));
  }

  return {
    $schema: "https://json-schema.org/draft/2020-12/schema",
    $id: "bundle.schema.json",
    title: "RefundGuardContracts",
    type: "object",
    additionalProperties: false,
    $defs,
  };
}

/**
 * Copy of the bundle for runtime validators: same rules, minus the project-only
 * `x-validation-only` marker, so a plain Ajv2020 (strict) can load it.
 */
export function toPublishedSchema(bundle: JsonSchema): JsonSchema {
  const copy = structuredClone(bundle);
  const strip = (node: unknown): void => {
    if (Array.isArray(node)) return node.forEach(strip);
    if (!isObject(node)) return;
    delete node["x-validation-only"];
    Object.values(node).forEach(strip);
  };
  strip(copy);
  return copy;
}

/** Copy of the bundle without validation-only defs, for type generators. */
export function toCodegenSchema(bundle: JsonSchema): JsonSchema {
  const copy = structuredClone(bundle);
  const defs = (copy.$defs ?? {}) as JsonSchema;
  const removed = new Set(Object.keys(defs).filter((name) => isValidationOnly(defs[name])));
  for (const name of removed) delete defs[name];

  const strip = (node: unknown): void => {
    if (Array.isArray(node)) return node.forEach(strip);
    if (!isObject(node)) return;
    if (Array.isArray(node.allOf)) {
      const kept = node.allOf.filter(
        (m) => !(isObject(m) && typeof m.$ref === "string" && removed.has(m.$ref.slice(LOCAL_PREFIX.length))),
      );
      if (kept.length === 0) delete node.allOf;
      else node.allOf = kept;
    }
    Object.values(node).forEach(strip);
  };
  strip(defs);
  return copy;
}
