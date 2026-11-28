import type { paths } from "@refundguard/contracts/bff";
import { HttpResponse } from "msw";
import { createOpenApiHttp } from "openapi-msw";
import { MockError } from "../store/state";

export const http = createOpenApiHttp<paths>();

/** Runs a handler body; a MockError becomes the docs/04 §0 error envelope. */
export async function guard<T>(response: { untyped(r: Response): unknown }, fn: () => T | Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (e) {
    if (e instanceof MockError) {
      return response.untyped(
        HttpResponse.json({ error: { code: e.code, message: e.message, details: e.details } }, { status: e.status }),
      ) as T;
    }
    throw e;
  }
}

export function normalizeVi(s: string): string {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
}
