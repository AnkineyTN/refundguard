import bundle from "@refundguard/contracts/bundle.schema.json";
import { Ajv2020, type ValidateFunction } from "ajv/dist/2020.js";
import addFormatsModule from "ajv-formats";

// ajv-formats ships CJS; normalise the default export.
const addFormats = ((addFormatsModule as unknown as { default?: typeof addFormatsModule }).default ??
  addFormatsModule) as unknown as (ajv: Ajv2020) => Ajv2020;

export type ContractDef = "capture_meta" | "step_params" | "verdict" | "challenge";

let ajv: Ajv2020 | null = null;
const cache = new Map<ContractDef, ValidateFunction>();

function validator(def: ContractDef): ValidateFunction {
  if (!ajv) {
    ajv = new Ajv2020({ allErrors: true, strictTuples: false });
    addFormats(ajv);
    ajv.addSchema(bundle as object);
  }
  let fn = cache.get(def);
  if (!fn) {
    fn = ajv.getSchema(`bundle.schema.json#/$defs/${def}`)!;
    cache.set(def, fn);
  }
  return fn;
}

/** Validates `data` against a contracts/ def. Returns error strings (empty = valid). */
export function contractErrors(def: ContractDef, data: unknown): string[] {
  const fn = validator(def);
  if (fn(data)) return [];
  return (fn.errors ?? []).map((e) => `${e.instancePath || "/"} ${e.message ?? "invalid"}`);
}
