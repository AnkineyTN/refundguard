import { contractFieldErrors } from "@/lib/contracts";
import { MockError } from "./state";

/** Validates a parsed JSON body against its contracts/ def; a miss is 400 validation_failed with per-field errors. */
export function contractBody<T>(def: string, data: unknown): T {
  const fields = contractFieldErrors(def, data);
  if (fields.length) throw new MockError(400, "validation_failed", "Thông tin chưa hợp lệ. Kiểm tra lại giúp bạn nhé.", { fields });
  return data as T;
}
