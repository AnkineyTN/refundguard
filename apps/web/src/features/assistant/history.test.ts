import type { AssistantHistoryItem } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { buildHistory, HISTORY_TEXT_MAX, MESSAGE_MAX, messageToSend } from "./history";

const turn = (n: number): AssistantHistoryItem => ({ role: n % 2 === 0 ? "user" : "assistant", text: `lượt ${n}` });

describe("buildHistory", () => {
  it("keeps the last 10 turns, oldest first", () => {
    const turns = Array.from({ length: 14 }, (_, n) => turn(n));
    const h = buildHistory(turns);
    expect(h).toHaveLength(10);
    expect(h[0]!.text).toBe("lượt 4");
    expect(h.at(-1)!.text).toBe("lượt 13");
  });

  it("returns fewer than 10 turns as they are, and none for a new chat", () => {
    expect(buildHistory([turn(0), turn(1)])).toEqual([turn(0), turn(1)]);
    expect(buildHistory([])).toEqual([]);
  });

  it("cuts a text longer than 2100 characters and copies the turns", () => {
    const long: AssistantHistoryItem = { role: "assistant", text: "a".repeat(HISTORY_TEXT_MAX + 50) };
    const [h] = buildHistory([long]);
    expect(h!.text).toHaveLength(HISTORY_TEXT_MAX);
    expect(long.text).toHaveLength(HISTORY_TEXT_MAX + 50);
  });
});

describe("messageToSend", () => {
  it("trims, and refuses an empty or a too long question", () => {
    expect(messageToSend("  Hồ sơ nào cần xem trước?  ")).toBe("Hồ sơ nào cần xem trước?");
    expect(messageToSend("   \n ")).toBeNull();
    expect(messageToSend("a".repeat(MESSAGE_MAX))).toHaveLength(MESSAGE_MAX);
    expect(messageToSend("a".repeat(MESSAGE_MAX + 1))).toBeNull();
    expect(messageToSend(` ${"a".repeat(MESSAGE_MAX)} `)).toHaveLength(MESSAGE_MAX);
  });
});
