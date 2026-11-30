import type { CaptureMeta } from "@refundguard/contracts/types";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/http";
import { resetStore, updateSettings } from "../store";
import { clearJar } from "../jar";
import { buyerHandlers } from "./buyer";

const server = setupServer(...buyerHandlers);
const warn = vi.spyOn(console, "warn");
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  resetStore();
  clearJar();
  updateSettings({ latency: "fast", scenario: "all_pass" });
  warn.mockClear();
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const SHOP = "k7m4q2xa";
const meta = (): CaptureMeta => ({
  beat_shown_at_client: new Date().toISOString(),
  frame_captured_at_client: [0, 1, 2].map(() => new Date().toISOString()),
  camera_label: "Back Camera",
  facing_mode: "environment",
  track_width: 1920,
  track_height: 1080,
  device_is_mobile: true,
  hidden_count: 0,
  camera_restarted: false,
  user_agent: "vitest",
});

async function put(url: string, bytes: number): Promise<Response> {
  return fetch(url, { method: "PUT", headers: { "Content-Type": "image/jpeg" }, body: new Blob([new Uint8Array(bytes)], { type: "image/jpeg" }) });
}

async function startRequest(picks = [1]) {
  const lookup = await api("buyer.orderLookup", { params: { shop_id: SHOP }, body: { order_code: "dh-7k2q9m" } });
  expect(lookup.items).toHaveLength(2);
  return api("buyer.createRequest", {
    params: { shop_id: SHOP },
    body: {
      order_code: lookup.order_code,
      buyer_name: "Trần Văn Minh",
      buyer_email: "minh@example.com",
      consent: true,
      items: picks.map((n) => ({ item_id: lookup.items[n]!.item_id, complaint_text: "Một chiếc chén bị nứt chân." })),
    },
  });
}

describe("buyer handlers", () => {
  it("walks lookup → create 2 items → 4 beats × 3 PUTs → done, every response on contract", async () => {
    expect((await api("buyer.shop", { params: { shop_id: SHOP } })).shop_name).toBe("Gốm Lan Bát Tràng");
    expect((await startRequest([0, 1])).capture_required).toBe(true);
    const session = await api("buyer.session", {});
    expect(session.status).toBe("open");
    expect(session.beats).toHaveLength(4);
    let next = "";
    for (const index of [1, 2, 3, 4]) {
      const beat = await api("buyer.nextBeat", { body: { camera_ready: true } });
      expect(beat.index).toBe(index);
      const urls = await api("buyer.uploadUrls", { params: { index } });
      for (const f of urls.frames) expect((await put(f.upload_url, 2000)).status).toBe(200);
      next = (await api("buyer.completeBeat", { params: { index }, body: { attempt: beat.attempt, capture_meta: meta() } })).next;
    }
    expect(next).toBe("done");
    expect((await api("buyer.session", {})).status).toBe("complete");
    expect(warn).not.toHaveBeenCalledWith("[contract]", expect.anything(), expect.anything(), expect.anything());
  });

  it("complete before 3 PUTs → frames_missing (422)", async () => {
    await startRequest();
    const beat = await api("buyer.nextBeat", { body: { camera_ready: true } });
    const urls = await api("buyer.uploadUrls", { params: { index: 1 } });
    await put(urls.frames[0]!.upload_url, 2000);
    await expect(api("buyer.completeBeat", { params: { index: 1 }, body: { attempt: beat.attempt, capture_meta: meta() } })).rejects.toMatchObject({
      status: 422,
      code: "frames_missing",
    });
  });

  it("frame > 1.5MB → frame_too_large (413)", async () => {
    await startRequest();
    const beat = await api("buyer.nextBeat", { body: { camera_ready: true } });
    const urls = await api("buyer.uploadUrls", { params: { index: 1 } });
    for (const [i, f] of urls.frames.entries()) await put(f.upload_url, i === 2 ? 1_600_000 : 2000);
    await expect(api("buyer.completeBeat", { params: { index: 1 }, body: { attempt: beat.attempt, capture_meta: meta() } })).rejects.toMatchObject({
      status: 413,
      code: "frame_too_large",
    });
  });

  it("no buyer cookie → unauthenticated", async () => {
    await expect(api("buyer.session", {})).rejects.toMatchObject({ status: 401, code: "unauthenticated" });
  });

  it("schema-invalid body → validation_failed with fields", async () => {
    await expect(
      api("buyer.createRequest", {
        params: { shop_id: SHOP },
        body: { order_code: "DH-7K2Q9M", buyer_name: "Minh", buyer_email: "not-an-email", consent: true, items: [{ item_id: "i1", complaint_text: "Bình bị mẻ." }] },
      }),
    ).rejects.toMatchObject({ status: 400, code: "validation_failed", details: { fields: expect.arrayContaining([expect.objectContaining({ field: "buyer_email" })]) } });
  });

  it("deleteFrames → 204", async () => {
    await startRequest();
    await expect(api("buyer.deleteFrames", {})).resolves.toBeUndefined();
  });
});
