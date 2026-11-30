import { http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { putFrame, uploadFailedVi, UploadError } from "@/api/upload";
import { guard } from "./common";

// WebKit's IndexedDB can refuse to store frame data; idb-keyval's set rejects the way Safari does.
vi.mock("idb-keyval", () => ({
  createStore: () => ({}),
  get: vi.fn(),
  del: vi.fn(),
  set: vi.fn().mockRejectedValue(new DOMException("Error preparing Blob/File data to be stored in object store", "UnknownError")),
}));
vi.stubGlobal("indexedDB", {});

const { buyerHandlers, saveFrame } = await import("./buyer");
const { getState, resetStore } = await import("../store");

const server = setupServer(...buyerHandlers, http.get("*/boom", () => guard(() => Promise.reject(new TypeError("x")))));
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

describe("mock frame storage", () => {
  it("a storage failure never fails the PUT", async () => {
    resetStore();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    await expect(saveFrame("frames/x.jpg", new ArrayBuffer(8))).resolves.toBeUndefined();
    const key = "frames/k7m4q2xa/r/b1-a1-f0.jpg";
    const url = `http://localhost/__mock-s3/${encodeURIComponent(key)}?exp=${Date.now() + 60_000}`;
    await expect(putFrame(url, new Blob([new Uint8Array(2000)], { type: "image/jpeg" }))).resolves.toBeUndefined();
    expect(getState().uploads[key]).toBe(2000);
    expect(warn).toHaveBeenCalledWith("[mock-s3] frame not stored", expect.any(String), expect.anything());
  });

  it("an unexpected mock exception is a 500 internal_error envelope, not a bare 500", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const res = await fetch("http://localhost/boom");
    expect(res.status).toBe(500);
    expect(await res.json()).toMatchObject({ error: { code: "internal_error", message_vi: expect.stringContaining("Bản mock gặp lỗi (TypeError)") } });
  });

  it("a failed PUT says so with its status", () => {
    expect(uploadFailedVi(new UploadError("failed", 500))).toBe("Tải ảnh lên không thành công (mã 500). Chụp lại nhịp này.");
    expect(uploadFailedVi(new UploadError("failed", 404))).toContain("Tải lại trang");
  });
});
