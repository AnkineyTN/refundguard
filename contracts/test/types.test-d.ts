import { expectTypeOf, test } from "vitest";
import type {
  AiRequest,
  BeatAttemptOutcome,
  BeatCheckOutcome,
  BeatView,
  BuyerOrderItem,
  BuyerRequestCreate,
  BuyerRequestItem,
  CaptureMeta,
  Challenge,
  ChallengeBeat,
  ClassificationItem,
  DecisionItem,
  DecisionRequest,
  Order,
  OrderCreateItem,
  OrderCreateRequest,
  OrderItem,
  OrderLookupResult,
  OrderRequestRef,
  RequestDetail,
  RequestItemView,
  RequestSummary,
  RequestLabel,
  Signal,
  Verdict,
  VerdictLabel,
} from "../generated/index.js";

test("BeatView accepts a server beat and rejects unknown keys", () => {
  const beat = {
    index: 2,
    role: "closeup",
    attempt: 1,
    max_attempts: 2,
    template_id: "closeup_point",
    product_names: ["Bình gốm men lam"],
    item_labels: ["Bình gốm men lam"],
    item_quantities: [1],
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
  expectTypeOf<RequestItemView["verdict"]>().toEqualTypeOf<Verdict | null>();
  expectTypeOf<RequestDetail["trust_score"]>().toEqualTypeOf<number | null>();
  expectTypeOf<AiRequest["mode"]>().toEqualTypeOf<"classify" | "check_beat" | "assess" | "extra_beat" | "assistant">();
});

test("an order has 1-10 lines, each a unit with its own item_id, price and request lock", () => {
  expectTypeOf<Order["items"]>().toEqualTypeOf<OrderItem[]>();
  expectTypeOf<OrderItem["item_id"]>().toEqualTypeOf<string>();
  expectTypeOf<OrderItem["price_vnd"]>().toEqualTypeOf<number>();
  expectTypeOf<Order["order_value_vnd"]>().toEqualTypeOf<number>();
  expectTypeOf<Order["active_requests"]>().toEqualTypeOf<OrderRequestRef[]>();
  expectTypeOf<OrderRequestRef["item_id"]>().toEqualTypeOf<string>();
  expectTypeOf<OrderCreateRequest["items"]>().toEqualTypeOf<OrderCreateItem[]>();
  expectTypeOf<OrderCreateItem["price_vnd"]>().toEqualTypeOf<number | undefined>();
  expectTypeOf<OrderLookupResult["items"]>().toEqualTypeOf<BuyerOrderItem[]>();
  expectTypeOf<BuyerOrderItem["has_active_request"]>().toEqualTypeOf<boolean>();

  const twoCups: OrderCreateRequest = {
    order_code: "DH-3C6V8B",
    items: [{ product_id: "01KB2W7N3P5R7T9V1X3Z5B7D9F" }, { product_id: "01KB2W7N3P5R7T9V1X3Z5B7D9F", price_vnd: 100000 }],
    // @ts-expect-error the server computes the order total from the lines
    order_value_vnd: 220000,
  };
  void twoCups;
});

test("one request covers several items, each with its own result and decision", () => {
  expectTypeOf<BuyerRequestCreate["items"]>().toEqualTypeOf<BuyerRequestItem[]>();
  expectTypeOf<BuyerRequestItem["item_id"]>().toEqualTypeOf<string>();
  expectTypeOf<BeatView["item_labels"]>().toEqualTypeOf<string[]>();
  expectTypeOf<BeatView["item_quantities"]>().toEqualTypeOf<number[]>();
  expectTypeOf<RequestDetail["items"]>().toEqualTypeOf<RequestItemView[]>();
  expectTypeOf<RequestItemView["classification"]>().toEqualTypeOf<ClassificationItem>();
  expectTypeOf<RequestItemView["verdict"]>().toEqualTypeOf<Verdict | null>();
  expectTypeOf<RequestSummary["label"]>().toEqualTypeOf<RequestLabel | null>();
  expectTypeOf<DecisionRequest["items"]>().toEqualTypeOf<DecisionItem[]>();
  expectTypeOf<Challenge["beats"]>().toEqualTypeOf<ChallengeBeat[]>();
  expectTypeOf<ChallengeBeat["role"]>().toEqualTypeOf<"overview" | "closeup" | "rotate" | "extra">();

  const body: BuyerRequestCreate = {
    order_code: "DH-7K2Q9M",
    buyer_name: "Trần Văn Minh",
    buyer_email: "minh.tran@example.com",
    consent: true,
    items: [{ item_id: "i1", complaint_text: "Bình giao tới bị mẻ ở miệng bình." }],
    // @ts-expect-error the complaint belongs to each item, not to the request
    complaint_text: "Bình giao tới bị mẻ ở miệng bình.",
  };
  void body;
});
