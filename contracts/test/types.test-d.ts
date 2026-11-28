import { expectTypeOf, test } from "vitest";
import type {
  CaptureMeta,
  ChallengeStep,
  FrameOutcome,
  Signal,
  StepCheckOutcome,
  Verdict,
  VerdictFrame,
} from "../generated/index.js";

test("ChallengeStep accepts a code step and rejects unknown keys", () => {
  const step = {
    index: 0,
    kind: "code_with_product",
    instruction_vi: "Viết mã K7M4 lên một tờ giấy, đặt cạnh sản phẩm và chụp sao cho thấy rõ cả hai.",
    params: { code: "K7M4" },
    time_limit_s: 60,
  } satisfies ChallengeStep;
  expectTypeOf(step).toMatchTypeOf<ChallengeStep>();

  const withExtra: ChallengeStep = {
    index: 0,
    kind: "code_with_product",
    instruction_vi: "x",
    params: { code: "K7M4" },
    time_limit_s: 60,
    // @ts-expect-error unknown key
    foo: 1,
  };
  void withExtra;
});

test("AI step outcome excludes late; frame outcome includes it", () => {
  // @ts-expect-error the AI service never returns late
  const o: StepCheckOutcome = "late";
  const f: FrameOutcome = "late";
  void o;
  void f;
});

test("CaptureMeta is snake_case only", () => {
  const meta: CaptureMeta = {
    captured_at_client: "2026-11-29T08:00:41.512Z",
    step_shown_at_client: "2026-11-29T08:00:00.230Z",
    camera_label: "",
    facing_mode: "environment",
    track_width: 1920,
    track_height: 1080,
    device_is_mobile: true,
    camera_restarted: false,
    user_agent: "ua",
    // @ts-expect-error camelCase belongs to the BFF API, not the contract
    hiddenCount: 0,
  };
  void meta;
});

test("array and nullable shapes", () => {
  expectTypeOf<Verdict["signals"]>().toEqualTypeOf<Signal[]>();
  expectTypeOf<VerdictFrame["s3_key"]>().toEqualTypeOf<string | null>();
});
