import { expectTypeOf, test } from "vitest";
import type {
  AiRequest,
  BeatAttemptOutcome,
  BeatCheckOutcome,
  BeatView,
  BuyerOrderItem,
  BuyerRequestCreate,
  CaptureMeta,
  Order,
  OrderCreateRequest,
  OrderItem,
  OrderLookupResult,
  OrderRequestRef,
  RequestDetail,
  RequestLabel,
  Signal,
  Verdict,
  VerdictLabel,
} from "../generated/index.js";

test("BeatView accepts a server beat and rejects unknown keys", () => {
  const beat = {
    index: 2,
    attempt: 1,
    max_attempts: 2,
    template_id: "closeup_point",
    instruction_vi: "Đưa máy lại gần, dùng ngón trỏ chỉ vào miệng bình từ phía trên.",
    time_limit_s: 20,
    issued_at: "2026-11-29T08:02:00.000Z",
    deadline_at: "2026-11-29T08:02:20.000Z",
    server_now: "2026-11-29T08:02:00.050Z",
  } satisfies BeatView;
  expectTypeOf(beat).toMatchTypeOf<BeatView>();

  const withExtra: BeatView = {
    ...beat,
    // @ts-expect-error unknown key
    params: { fingers: 3 },
  };
  void withExtra;
});

test("the 20-second limit and the 2 tries are fixed by the contract", () => {
  // @ts-expect-error time_limit_s is the literal 20
  const limit: BeatView["time_limit_s"] = 30;
  void limit;
});

test("group (c) label exists only at the request level", () => {
  const inbox: RequestLabel = "not_photo_verified";
  // @ts-expect-error a verdict (groups a and b) never carries the group (c) label
  const verdict: VerdictLabel = "not_photo_verified";
  void inbox;
  void verdict;
});

test("AI beat outcome excludes late; the recorded attempt outcome includes it", () => {
  // @ts-expect-error the AI package never returns late
  const o: BeatCheckOutcome = "late";
  const a: BeatAttemptOutcome = "late";
  void o;
  void a;
});

test("CaptureMeta is snake_case only", () => {
  const meta: CaptureMeta = {
    beat_shown_at_client: "2026-11-29T08:02:00.180Z",
    frame_captured_at_client: ["2026-11-29T08:02:11.410Z", "2026-11-29T08:02:12.020Z", "2026-11-29T08:02:12.630Z"],
    camera_label: "",
    facing_mode: "environment",
    track_width: 1920,
    track_height: 1080,
    device_is_mobile: true,
    camera_restarted: false,
    user_agent: "ua",
    // @ts-expect-error camelCase is not part of the contract
    hiddenCount: 0,
  };
  void meta;
});

test("array, nullable and union shapes", () => {
  expectTypeOf<Verdict["signals"]>().toEqualTypeOf<Signal[]>();
  expectTypeOf<RequestDetail["verdict"]>().toEqualTypeOf<Verdict | null>();
  expectTypeOf<RequestDetail["trust_score"]>().toEqualTypeOf<number | null>();
  expectTypeOf<AiRequest["mode"]>().toEqualTypeOf<"classify" | "check_beat" | "assess">();
});

test("an order has 1-N items and the buyer names the item of each request", () => {
  expectTypeOf<Order["items"]>().toEqualTypeOf<OrderItem[]>();
  expectTypeOf<Order["active_requests"]>().toEqualTypeOf<OrderRequestRef[]>();
  expectTypeOf<OrderRequestRef["product_id"]>().toEqualTypeOf<string>();
  expectTypeOf<OrderCreateRequest["product_ids"]>().toEqualTypeOf<string[]>();
  expectTypeOf<OrderLookupResult["items"]>().toEqualTypeOf<BuyerOrderItem[]>();
  expectTypeOf<BuyerOrderItem["has_active_request"]>().toEqualTypeOf<boolean>();

  // @ts-expect-error product_id is required: the buyer picks one item, also for group (c)
  const body: BuyerRequestCreate = {
    order_code: "DH-7K2Q9M",
    buyer_name: "Trần Văn Minh",
    buyer_phone: "0987654321",
    complaint_text: "Bình giao tới bị mẻ ở miệng bình.",
    consent: true,
  };
  void body;
});
