import type { DecisionEmailView } from "@refundguard/contracts/types";
import { describe, expect, it } from "vitest";
import { latestEmailFor } from "./decisionEmails";

const email = (round: number, item_ids: string[]): DecisionEmailView => ({
  email_id: `01KB33C5D7E9F1G3H5J7K9M1N3-${round}`,
  created_at: "2026-12-02T09:00:00.000Z",
  item_ids,
  status: "sent",
  error_vi: null,
  subject: "Shop đã xử lý yêu cầu hoàn hàng của bạn",
  body_text: "Chào bạn,",
  sent_at: "2026-12-02T09:00:00.100Z",
});

describe("latestEmailFor", () => {
  it("takes the newest email that holds the line (the list is newest last)", () => {
    const emails = [email(1, ["i1", "i2"]), email(2, ["i2"])];
    expect(latestEmailFor(emails, "i1")?.email_id).toMatch(/-1$/);
    expect(latestEmailFor(emails, "i2")?.email_id).toMatch(/-2$/);
    expect(latestEmailFor(emails, "i3")).toBeNull();
  });

  it("treats a missing or null list (older server) as no email", () => {
    expect(latestEmailFor(undefined, "i1")).toBeNull();
    expect(latestEmailFor(null, "i1")).toBeNull();
  });
});
