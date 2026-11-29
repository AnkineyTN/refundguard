import { describe, expect, it } from "vitest";
import { classifyCameraError, detectCameraSupport, isInAppBrowser } from "./support";

const md = (devices: Partial<MediaDeviceInfo>[]) =>
  ({ getUserMedia: async () => null, enumerateDevices: async () => devices }) as unknown as MediaDevices;

describe("camera support", () => {
  it("detectCameraSupport returns no_api / no_device / ok", async () => {
    expect(await detectCameraSupport(undefined)).toBe("no_api");
    expect(await detectCameraSupport(md([{ kind: "audioinput" }]))).toBe("no_device");
    expect(await detectCameraSupport(md([{ kind: "videoinput" }]))).toBe("ok");
  });

  it("classifyCameraError maps denied / no_device / transient", () => {
    expect(classifyCameraError(new DOMException("x", "NotAllowedError"))).toBe("denied");
    expect(classifyCameraError(new DOMException("x", "NotFoundError"))).toBe("no_device");
    expect(classifyCameraError(new DOMException("x", "NotReadableError"))).toBeNull();
  });

  it("isInAppBrowser spots Zalo / Facebook / Gmail webviews", () => {
    expect(isInAppBrowser("Mozilla/5.0 (iPhone) Zalo iOS/1")).toBe(true);
    expect(isInAppBrowser("Mozilla/5.0 [FBAN/FBIOS]")).toBe(true);
    expect(isInAppBrowser("Mozilla/5.0 (iPhone) Version/17.0 Mobile Safari/604.1")).toBe(false);
  });
});
