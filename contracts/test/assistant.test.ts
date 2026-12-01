import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { bundleSchemas } from "../scripts/bundle.js";
import { createAjv, loadSchemaFiles, type JsonSchema } from "../scripts/schemas.js";

// The seller's assistant (P1, task B6a1): the rules that only ajv checks, one case per branch,
// and the promise that no tool result can carry a buyer's name, email or phone number.

const contractsDir = join(import.meta.dirname, "..");
const files = loadSchemaFiles(contractsDir);
const ajv = createAjv(files.map((f) => f.schema));
const bundle = bundleSchemas(files);
const bundleAjv = createAjv([bundle]);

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

const step = (data: unknown) => isValid("assistant.schema.json", "assistant_step", data);
const toolResult = (data: unknown) => isValid("assistant.schema.json", "assistant_tool_result", data);
const getRequestData = (data: unknown) => isValid("assistant.schema.json", "assistant_get_request_data", data);
const turnInput = (data: unknown) => isValid("assistant.schema.json", "assistant_turn_input", data);
const toolCall = (data: unknown) => isValid("assistant.schema.json", "assistant_tool_call", data);
const assistantRequest = (data: unknown) => isValid("assistant.schema.json", "assistant_request", data);
const reply = (data: unknown) => isValid("assistant.schema.json", "assistant_reply", data);

describe("AssistantStep", () => {
  const tools = example("assistant_step.tools");
  const answer = example("assistant_step.answer");

  it("accepts a tools step and an answer step", () => {
    expect(step(tools)).toBe(true);
    expect(step(answer)).toBe(true);
  });

  it("kind tools: needs 1 to 3 calls, and no answer, no cited request, no draft", () => {
    expect(step({ ...clone(tools), calls: [] })).toBe(false);
    expect(step({ ...clone(tools), calls: [...tools.calls, ...tools.calls] })).toBe(false);
    expect(step({ ...clone(tools), answer_vi: "Có 14 yêu cầu." })).toBe(false);
    expect(step({ ...clone(tools), cited_request_ids: answer.cited_request_ids })).toBe(false);
    expect(step({ ...clone(tools), drafts: answer.drafts })).toBe(false);
  });

  it("kind answer: no call, and an answer", () => {
    expect(step({ ...clone(answer), calls: tools.calls })).toBe(false);
    expect(step({ ...clone(answer), answer_vi: null })).toBe(false);
    expect(step({ ...clone(answer), cited_request_ids: [], drafts: [] })).toBe(true);
  });

  it("holds at most 10 cited ids and 3 drafts", () => {
    const id = answer.cited_request_ids[0];
    expect(step({ ...clone(answer), cited_request_ids: Array(10).fill(id) })).toBe(true);
    expect(step({ ...clone(answer), cited_request_ids: Array(11).fill(id) })).toBe(false);
    expect(step({ ...clone(answer), drafts: Array(4).fill(answer.drafts[0]) })).toBe(false);
  });

  it("a draft names a decision and carries no text: the API fills the text", () => {
    expect(step({ ...clone(answer), drafts: [{ ...answer.drafts[0], text_vi: "tự viết" }] })).toBe(false);
    expect(step({ ...clone(answer), drafts: [{ ...answer.drafts[0], decision: "approve" }] })).toBe(false);
  });
});

describe("AssistantToolCall", () => {
  const call = example("assistant_step.tools").calls[0];

  it("is a flat object: every parameter is present, null when unused", () => {
    expect(toolCall(call)).toBe(true);
    const { days: _days, ...withoutDays } = clone(call);
    expect(toolCall(withoutDays)).toBe(false);
  });

  it("takes no shop_id, and no tool beyond the three read-only ones", () => {
    expect(toolCall({ ...clone(call), shop_id: "k7m4q2xa" })).toBe(false);
    expect(toolCall({ ...clone(call), tool: "set_decision" })).toBe(false);
  });

  it("limits days to 1 to 30 and request_id to a ULID", () => {
    expect(toolCall({ ...clone(call), days: 30 })).toBe(true);
    expect(toolCall({ ...clone(call), days: 31 })).toBe(false);
    expect(toolCall({ ...clone(call), days: 0 })).toBe(false);
    expect(toolCall({ ...clone(call), tool: "get_request", request_id: "abc" })).toBe(false);
  });
});

describe("AssistantToolResult", () => {
  const list = example("assistant_tool_result.list");
  const detail = example("assistant_tool_result.get-request");
  const stats = example("assistant_tool_result.stats");
  const byTool: Record<string, Json> = { list_requests: list, get_request: detail, get_stats: stats };

  it("accepts each tool with its own shape, a not-found answer and bad arguments", () => {
    for (const name of ["list", "get-request", "not-found", "stats", "bad-arguments"]) {
      expect(toolResult(example(`assistant_tool_result.${name}`)), name).toBe(true);
    }
  });

  it("rejects data that is not the shape of the tool, for every pair", () => {
    for (const [tool] of Object.entries(byTool)) {
      for (const [other, sample] of Object.entries(byTool)) {
        const swapped = { ...clone(sample), tool };
        expect(toolResult(swapped), `${tool} with data of ${other}`).toBe(tool === other);
      }
    }
  });

  it("ok true: no error_code, and data", () => {
    expect(toolResult({ ...clone(list), error_code: "bad_arguments" })).toBe(false);
    expect(toolResult({ ...clone(list), data: null })).toBe(false);
  });

  it("ok false: an error_code and no data", () => {
    const bad = example("assistant_tool_result.bad-arguments");
    expect(toolResult({ ...clone(bad), error_code: null })).toBe(false);
    expect(toolResult({ ...clone(bad), data: list.data })).toBe(false);
    expect(toolResult({ ...clone(bad), error_code: "not_found" })).toBe(true);
  });

  it("caps the list at 20 requests", () => {
    const row = list.data.requests[0];
    expect(toolResult({ ...clone(list), data: { requests: Array(20).fill(row), total_matching: 25 } })).toBe(true);
    expect(toolResult({ ...clone(list), data: { requests: Array(21).fill(row), total_matching: 25 } })).toBe(false);
  });

  it("found false carries no request, found true carries one", () => {
    expect(getRequestData({ found: false, request: null })).toBe(true);
    expect(getRequestData({ found: true, request: null })).toBe(false);
    expect(getRequestData({ found: false, request: detail.data.request })).toBe(false);
  });

  it("the masked complaint of the example keeps no phone number or email", () => {
    const text = JSON.stringify(detail);
    expect(text).toContain("[đã ẩn]");
    expect(text).not.toMatch(/\b0\d{9}\b|@/);
  });
});

describe("no buyer data in a tool result", () => {
  // Every property name reachable from AssistantToolResult through $ref, in the bundled schema.
  const defs = bundle.$defs as Record<string, JsonSchema>;

  function reachableDefs(start: string): Set<string> {
    const seen = new Set<string>();
    const queue = [start];
    while (queue.length > 0) {
      const name = queue.pop()!;
      if (seen.has(name)) continue;
      seen.add(name);
      const walk = (node: unknown): void => {
        if (Array.isArray(node)) return node.forEach(walk);
        if (typeof node !== "object" || node === null) return;
        for (const [k, v] of Object.entries(node)) {
          if (k === "$ref" && typeof v === "string") queue.push(v.slice("#/$defs/".length));
          else walk(v);
        }
      };
      walk(defs[name]);
    }
    return seen;
  }

  function propertyNames(names: Set<string>): string[] {
    const out: string[] = [];
    const walk = (node: unknown): void => {
      if (Array.isArray(node)) return node.forEach(walk);
      if (typeof node !== "object" || node === null) return;
      for (const [k, v] of Object.entries(node)) {
        if (k === "properties" && typeof v === "object" && v !== null) out.push(...Object.keys(v));
        walk(v);
      }
    };
    for (const name of names) walk(defs[name]);
    return out;
  }

  const PERSONAL = /(^name$|full_name|email|phone|contact|buyer|address)/i;

  it("AssistantToolResult does not reach the buyer contact def", () => {
    const reached = reachableDefs("assistant_tool_result");
    expect(reached.has("assistant_list_data")).toBe(true);
    expect(reached.has("assistant_request_detail")).toBe(true);
    for (const forbidden of ["buyer_contact", "request_detail", "email", "phone_vn"]) {
      expect(reached.has(forbidden), forbidden).toBe(false);
    }
  });

  it("no property name of a tool result or of the call is personal data", () => {
    const reached = reachableDefs("assistant_tool_result");
    for (const n of reachableDefs("assistant_tool_call")) reached.add(n);
    const names = propertyNames(reached);
    expect(names).toContain("product_name");
    expect(names.filter((n) => PERSONAL.test(n))).toEqual([]);
  });

  it("the scan does catch a personal property (it is not vacuous)", () => {
    expect(PERSONAL.test("full_name")).toBe(true);
    expect(PERSONAL.test("buyer_email")).toBe(true);
    expect(PERSONAL.test("product_name")).toBe(false);
  });
});

describe("AiAssistantRequest", () => {
  const request = example("ai_assistant_request.docs");
  const input = request.input as Json;

  it("is an AiRequest with mode assistant", () => {
    expect(isValid("ai-envelope.schema.json", "ai_request", request)).toBe(true);
    expect(isValid("ai-envelope.schema.json", "ai_request", { ...clone(request), mode: "assess" })).toBe(false);
  });

  it("limits message to 500 characters, history to 10 turns of 2000, steps to 12, rounds_left to 0..4", () => {
    expect(turnInput({ ...clone(input), message: "a".repeat(500) })).toBe(true);
    expect(turnInput({ ...clone(input), message: "a".repeat(501) })).toBe(false);
    expect(turnInput({ ...clone(input), message: "" })).toBe(false);
    const turn = { role: "user", text: "a".repeat(2000) };
    expect(turnInput({ ...clone(input), history: Array(10).fill(turn) })).toBe(true);
    expect(turnInput({ ...clone(input), history: Array(11).fill(turn) })).toBe(false);
    expect(turnInput({ ...clone(input), history: [{ ...turn, text: "a".repeat(2001) }] })).toBe(false);
    expect(turnInput({ ...clone(input), steps: Array(12).fill(input.steps[0]) })).toBe(true);
    expect(turnInput({ ...clone(input), steps: Array(13).fill(input.steps[0]) })).toBe(false);
    expect(turnInput({ ...clone(input), rounds_left: 0 })).toBe(true);
    expect(turnInput({ ...clone(input), rounds_left: 5 })).toBe(false);
  });

  it("rejected_request_ids holds at most 10 ULIDs: the ids of the one correction round", () => {
    const id = example("assistant_step.answer").cited_request_ids[0];
    expect(turnInput({ ...clone(input), rounds_left: 0, rejected_request_ids: [id] })).toBe(true);
    expect(turnInput({ ...clone(input), rejected_request_ids: Array(11).fill(id) })).toBe(false);
    expect(turnInput({ ...clone(input), rejected_request_ids: ["abc"] })).toBe(false);
  });

  it("today is a date, and the input has no field for a shop", () => {
    expect(turnInput({ ...clone(input), today: "2026-12-01T00:00:00Z" })).toBe(false);
    expect(turnInput({ ...clone(input), shop_id: "k7m4q2xa" })).toBe(false);
  });

  it("the LLM usage of an assistant round names the task assistant", () => {
    const usage = example("assistant_step.answer").llm_usage[0];
    expect(usage.task).toBe("assistant");
    expect(isValid("common.schema.json", "llm_usage", usage)).toBe(true);
  });
});

describe("HTTP body and reply of endpoint 32", () => {
  const body = example("assistant_request.docs");
  const answer = example("assistant_reply.docs");

  it("accepts the examples", () => {
    expect(assistantRequest(body)).toBe(true);
    expect(reply(answer)).toBe(true);
  });

  it("the body is only message and history, with the same limits", () => {
    expect(assistantRequest({ ...clone(body), shop_id: "k7m4q2xa" })).toBe(false);
    expect(assistantRequest({ message: "Xin chào" })).toBe(false);
    expect(assistantRequest({ ...clone(body), message: "a".repeat(501) })).toBe(false);
  });

  it("a draft of the reply carries the stored text; each step names its tool", () => {
    const { text_vi: _text, ...withoutText } = clone(answer.drafts[0]);
    expect(reply({ ...clone(answer), drafts: [withoutText] })).toBe(false);
    expect(reply({ ...clone(answer), steps: [{ tool: "set_decision", request_id: null, summary_vi: "x" }] })).toBe(false);
  });

  it("messages_left_today is not negative", () => {
    expect(reply({ ...clone(answer), messages_left_today: 0 })).toBe(true);
    expect(reply({ ...clone(answer), messages_left_today: -1 })).toBe(false);
  });
});

describe("additive change", () => {
  it("LlmTask gains assistant and keeps the three it had", () => {
    const task = (bundle.$defs as Record<string, Json>).llm_task;
    expect(task.enum).toEqual(["classify", "check_beat", "assess", "assistant"]);
  });
});
