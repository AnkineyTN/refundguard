import type { BuyerSession, HandoffCreated } from "@refundguard/contracts/types";
import type { BuyerCookie } from "../jar";
import { getSession, sessionFor } from "./session";
import { addLog, iso, LIMITS, MockError, randomToken, type Ctx, type MockState } from "./state";

/** Endpoint 22: one-time token, 10 minutes, carried after `#` so it never reaches a server log. */
export function createHandoff(state: MockState, ctx: Ctx, requestId: string, dev: string): HandoffCreated {
  const s = sessionFor(state, ctx, requestId, dev);
  if (s.beats.every((b) => b.status === "passed" || b.status === "failed")) {
    throw new MockError(409, "session_complete", "Bạn đã chụp xong.");
  }
  const token = randomToken(ctx, 43);
  const expires = ctx.now + LIMITS.handoffTtlMs;
  state.handoffs[token] = { request_id: requestId, expires_at: expires, used: false };
  return { handoff_url: `${ctx.origin}/h#${token}`, expires_at: iso(expires) };
}

/** Endpoint 23: the phone takes over the session with a new device id; the old cookie gets session_moved. */
export function redeemHandoff(state: MockState, ctx: Ctx, token: string): { session: BuyerSession; cookie: BuyerCookie } {
  const h = state.handoffs[token];
  if (!h || h.used || ctx.now > h.expires_at) {
    throw new MockError(410, "handoff_invalid", "Mã QR đã dùng hoặc hết hạn. Tạo mã mới trên máy tính.");
  }
  h.used = true;
  const s = state.sessions[h.request_id];
  if (!s) throw new MockError(410, "handoff_invalid", "Mã QR không còn hiệu lực.");
  s.dev = randomToken(ctx, 16);
  addLog(state.requests[h.request_id]!, ctx, "buyer", "handoff_redeemed", "Phiên chụp chuyển sang điện thoại.");
  return { session: getSession(state, ctx, h.request_id, s.dev), cookie: { request_id: h.request_id, dev: s.dev } };
}
