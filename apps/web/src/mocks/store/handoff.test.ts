import { describe, expect, it } from "vitest";
import { contractErrors } from "@/lib/contracts";
import { createHandoff, redeemHandoff } from "./handoff";
import { createRequest } from "./request";
import { getSession, nextBeat } from "./session";
import { fixture } from "./testkit";

function started() {
  const f = fixture();
  const { requestId, dev } = createRequest(f.state, f.ctx, "k7m4q2xa", {
    order_code: "DH-7K2Q9M",
    product_id: "01KB2X9R4M7P3Q5S8T2V6W0YZA",
    buyer_name: "Minh",
    buyer_phone: "0987654321",
    complaint_text: "Bình bị mẻ miệng.",
    consent: true,
  });
  return { ...f, rid: requestId, dev };
}

const tokenOf = (url: string) => url.split("#")[1]!;

describe("device handoff", () => {
  it("handoff url is /h#<43-char token> and expires in 10 minutes", () => {
    const f = started();
    const h = createHandoff(f.state, f.ctx, f.rid, f.dev);
    expect(contractErrors("handoff_created", h)).toEqual([]);
    expect(h.handoff_url).toMatch(/^http:\/\/localhost\/h#[A-Za-z0-9_-]{43}$/);
    expect(Date.parse(h.expires_at) - f.ctx.now).toBe(10 * 60_000);
  });

  it("redeem is single use", () => {
    const f = started();
    const token = tokenOf(createHandoff(f.state, f.ctx, f.rid, f.dev).handoff_url);
    const out = redeemHandoff(f.state, f.ctx, token);
    expect(out.cookie.request_id).toBe(f.rid);
    expect(out.cookie.dev).not.toBe(f.dev);
    expect(contractErrors("buyer_session", out.session)).toEqual([]);
    expect(() => redeemHandoff(f.state, f.ctx, token)).toThrow(expect.objectContaining({ status: 410, code: "handoff_invalid" }));
  });

  it("desktop sees session_moved after the phone redeems", () => {
    const f = started();
    const token = tokenOf(createHandoff(f.state, f.ctx, f.rid, f.dev).handoff_url);
    const phone = redeemHandoff(f.state, f.ctx, token).cookie;
    expect(() => nextBeat(f.state, f.ctx, f.rid, f.dev, { camera_ready: true })).toThrow(expect.objectContaining({ status: 409, code: "session_moved" }));
    expect(getSession(f.state, f.ctx, f.rid, phone.dev).status).toBe("open");
  });

  it("expired after 10 min", () => {
    const f = started();
    const token = tokenOf(createHandoff(f.state, f.ctx, f.rid, f.dev).handoff_url);
    f.tick(10 * 60_000 + 1);
    expect(() => redeemHandoff(f.state, f.ctx, token)).toThrow(expect.objectContaining({ code: "handoff_invalid" }));
  });

  it("unknown token → handoff_invalid", () => {
    const f = started();
    expect(() => redeemHandoff(f.state, f.ctx, "x".repeat(43))).toThrow(expect.objectContaining({ code: "handoff_invalid" }));
  });

  it("no handoff for a finished or expired session", () => {
    const f = started();
    f.tick(31 * 60_000);
    expect(() => createHandoff(f.state, f.ctx, f.rid, f.dev)).toThrow(expect.objectContaining({ code: "session_expired" }));
  });
});
