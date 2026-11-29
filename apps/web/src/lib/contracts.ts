import bundle from "@refundguard/contracts/bundle.schema.json";
import { Ajv2020, type ValidateFunction } from "ajv/dist/2020.js";
import addFormatsModule from "ajv-formats";

// ajv-formats ships CJS; normalise the default export.
const addFormats = ((addFormatsModule as unknown as { default?: typeof addFormatsModule }).default ??
  addFormatsModule) as unknown as (ajv: Ajv2020) => Ajv2020;

let ajv: Ajv2020 | null = null;
const cache = new Map<string, ValidateFunction>();

function validator(def: string): ValidateFunction {
  if (!ajv) {
    ajv = new Ajv2020({ allErrors: true, strictTuples: false });
    addFormats(ajv);
    ajv.addSchema(bundle as object);
  }
  let fn = cache.get(def);
  if (!fn) {
    const found = ajv.getSchema(`bundle.schema.json#/$defs/${def}`);
    if (!found) throw new Error(`unknown contract def ${def}`);
    fn = found;
    cache.set(def, fn);
  }
  return fn;
}

/** Validates `data` against a contracts/ def. Returns error strings (empty = valid). */
export function contractErrors(def: string, data: unknown): string[] {
  const fn = validator(def);
  if (fn(data)) return [];
  return (fn.errors ?? []).map((e) => `${e.instancePath || "/"} ${e.message ?? "invalid"}`);
}

/** Field-level errors in the api_field_error shape (dot paths, e.g. `image_ids.0`). */
export function contractFieldErrors(def: string, data: unknown): { field: string; message_vi: string }[] {
  const fn = validator(def);
  if (fn(data)) return [];
  const out = new Map<string, string>();
  for (const e of fn.errors ?? []) {
    const base = e.instancePath.replace(/^\//, "").replaceAll("/", ".");
    const missing = (e.params as { missingProperty?: string }).missingProperty;
    const extra = (e.params as { additionalProperty?: string }).additionalProperty;
    const field = [base, missing ?? extra].filter(Boolean).join(".") || "body";
    if (!out.has(field)) out.set(field, missing ? "Thiếu thông tin này." : "Giá trị chưa hợp lệ.");
  }
  return [...out].map(([field, message_vi]) => ({ field, message_vi }));
}
