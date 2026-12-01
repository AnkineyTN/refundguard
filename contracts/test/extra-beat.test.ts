import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { bundleSchemas } from "../scripts/bundle.js";
import { createAjv, loadSchemaFiles } from "../scripts/schemas.js";

// The extra beat (P1, task A7a1): the rules that only ajv checks, one case per branch.

const contractsDir = join(import.meta.dirname, "..");
const files = loadSchemaFiles(contractsDir);
const ajv = createAjv(files.map((f) => f.schema));
const bundleAjv = createAjv([bundleSchemas(files)]);

type Json = Record<string, any>;

function example(name: string): Json {
  return JSON.parse(readFileSync(join(contractsDir, "examples", "valid", `${name}.json`), "utf8")) as Json;
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

function isValid(file: string, def: string, data: unknown): boolean {
  const perFile = ajv.getSchema(`${file}#/$defs/${def}`);
  const bundled = bundleAjv.getSchema(`bundle.schema.json#/$defs/${def}`);
  if (!perFile || !bundled) throw new Error(`no validator for ${def}`);
  const a = perFile(data) as boolean;
  const b = bundled(data) as boolean;
  expect(b, `bundled and per-file validators disagree on ${def}`).toBe(a);
  return a;
}

const result = (data: unknown) => isValid("extra-beat.schema.json", "extra_beat_result", data);
const template = (data: unknown) => isValid("catalog.schema.json", "beat_template", data);

describe("ExtraBeatResult", () => {
  const ok = example("extra_beat_result.ok");
  const noTemplate = example("extra_beat_result.no-template");

  it("accepts ok with an extra beat for one item, and a reason without a beat", () => {
    expect(result(ok)).toBe(true);
    expect(result(noTemplate)).toBe(true);
    for (const reason of ["label_not_eligible", "hard_rule", "no_weak_signal"]) {
      expect(result({ ...clone(noTemplate), reason, target_signal: null })).toBe(true);
    }
  });

  it("rejects ok without a beat", () => {
    expect(result({ ...clone(ok), beat: null })).toBe(false);
  });

  it("rejects ok with a beat that is not an extra beat, or that names two items", () => {
    const wrongRole = clone(ok);
    wrongRole.beat.role = "closeup";
    expect(result(wrongRole)).toBe(false);
    const twoItems = clone(ok);
    twoItems.beat.item_ids = ["i1", "i2"];
    expect(result(twoItems)).toBe(false);
  });

  it("rejects any other reason with a beat", () => {
    for (const reason of ["label_not_eligible", "hard_rule", "no_weak_signal", "no_template"]) {
      expect(result({ ...clone(ok), reason })).toBe(false);
    }
  });

  it("has no model usage: llm_usage is always empty", () => {
    const usage = { ...example("verdict.trusted").llm_usage[0] };
    expect(result({ ...clone(ok), llm_usage: [usage] })).toBe(false);
  });
});

describe("AiExtraBeatRequest", () => {
  const request = example("ai_extra_beat_request.docs");

  it("is an AiRequest with mode extra_beat", () => {
    expect(isValid("ai-envelope.schema.json", "ai_request", request)).toBe(true);
    expect(isValid("ai-envelope.schema.json", "ai_request", { ...clone(request), mode: "assess" })).toBe(false);
  });

  it("only takes the groups that go into the challenge", () => {
    const notVerifiable = clone(request);
    notVerifiable.input.group = "not_verifiable";
    expect(isValid("ai-envelope.schema.json", "ai_extra_beat_request", notVerifiable)).toBe(false);
  });
});

describe("BeatTemplate.target_signal", () => {
  const base = {
    id: "extra_damage_angle",
    role: "extra",
    wrong_item_kind: null,
    random_params: ["rotate"],
    instruction_vi: "Nghiêng {product_name} sang {rotate_vi}.",
    must_see_en: "The damage is seen from another angle.",
    measured_accuracy_pct: null,
  };

  it("is required for an extra template and not allowed on any other role", () => {
    expect(template({ ...base, target_signal: "damage_consistency" })).toBe(true);
    expect(template(base)).toBe(false);
    expect(template({ ...base, role: "closeup", target_signal: "damage_consistency" })).toBe(false);
    expect(template({ ...base, role: "closeup" })).toBe(true);
  });

  it("takes only a signal key", () => {
    expect(template({ ...base, target_signal: "weight" })).toBe(false);
  });
});

describe("optional P1 fields of the existing responses", () => {
  it("BuyerSession and RequestDetail stay valid without them", () => {
    const session = example("buyer_session.docs");
    for (const key of ["extra_expires_at", "extra_items", "server_now"]) expect(session).not.toHaveProperty(key);
    expect(isValid("api-buyer.schema.json", "buyer_session", session)).toBe(true);
    const detail = example("request_detail.trusted");
    for (const key of ["extra_deadline_at"]) expect(detail).not.toHaveProperty(key);
    expect(detail.items[0]).not.toHaveProperty("extra_beat");
    expect(isValid("api-seller.schema.json", "request_detail", detail)).toBe(true);
  });

  it("the extra_pending session carries the invitation, and never a signal, label or score", () => {
    const session = example("buyer_session.extra-pending");
    expect(session.status).toBe("extra_pending");
    expect(session.extra_expires_at).toEqual(expect.any(String));
    expect(session.extra_items.length).toBeGreaterThan(0);
    expect(JSON.stringify(session)).not.toMatch(/target_signal|"label"|trust_score|"signals?"/);
  });

  it("the waiting request shows the target signal to the seller", () => {
    const detail = example("request_detail.awaiting-extra");
    expect(detail.status).toBe("awaiting_extra");
    expect(detail.items[0].extra_beat).toEqual({ status: "pending", target_signal: "damage_consistency", beat_index: 4 });
    expect(detail.capture.at(-1).role).toBe("extra");
  });
});
