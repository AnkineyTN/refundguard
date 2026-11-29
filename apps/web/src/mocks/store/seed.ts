import { iso, type MockOrder, type MockProduct, type MockRequest, type MockShop, type MockState } from "./state";
import { buildVerdict } from "./verdict";

export const DEMO_SHOP_ID = "k7m4q2xa";
export const DEMO_LOGIN = { phone: "0912345678", password: "demo1234" } as const;

const P = {
  vase: "01KB2X9R4M7P3Q5S8T2V6W0YZA",
  bowls: "01KB2X9T6N8Q4R6S9V3W7X1YZB",
  shirt: "01KB2XA1B2C3D4E5F6G7H8J9KM",
  earbuds: "01KB2XB3C5D7E9F1G3H5J7K9MN",
} as const;

const imgs = (prefix: string, ids: string[]) => ids.map((image_id, i) => ({ image_id, path: `/mock-assets/${prefix}-${i + 1}.svg` }));

/** Demo data: one shop, 4 products, 3 orders (one with several products, one partly claimed). */
export function seedState(now: number): MockState {
  const at = (minAgo: number) => iso(now - minAgo * 60_000);
  const shop: MockShop = {
    shop_id: DEMO_SHOP_ID,
    shop_name: "Gốm Lan Bát Tràng",
    full_name: "Nguyễn Thị Lan",
    phone: DEMO_LOGIN.phone,
    password: DEMO_LOGIN.password,
    is_demo: true,
    failed_logins: [],
  };
  const product = (product_id: string, name: string, images: MockProduct["images"]): MockProduct => ({
    product_id,
    shop_id: DEMO_SHOP_ID,
    name,
    images,
    created_at: at(600),
    is_sample: true,
  });
  const products = [
    product(P.vase, "Bình gốm men lam", imgs("mug-01", ["01KB2X8M1C3D5F7H9J2K4M6N8P", "01KB2X8M1C3D5F7H9J2K4M6N8Q"])),
    product(P.bowls, "Bộ 6 chén men rạn", imgs("giftbox-05", ["01KB2X8N2D4E6G8J0K3M5N7P9Q"])),
    product(P.shirt, "Áo thun cotton xanh", imgs("tshirt-03", ["01KB2X8P3E5F7H9K1M4N6P8R0S", "01KB2X8P3E5F7H9K1M4N6P8R0T"])),
    product(P.earbuds, "Tai nghe không dây", imgs("earbud-04", ["01KB2X8Q4F6G8J0M2N5P7Q9S1T"])),
  ];
  const name = (id: string) => products.find((p) => p.product_id === id)!.name;
  const order = (order_code: string, ids: string[], value: number | null, minAgo: number): MockOrder => ({
    shop_id: DEMO_SHOP_ID,
    order_code,
    items: ids.map((product_id) => ({ product_id, product_name: name(product_id) })),
    order_value_vnd: value,
    created_at: at(minAgo),
    is_trial: false,
    active_requests: {},
  });
  const orders = [
    order("DH-7K2Q9M", [P.vase, P.bowls], 1_350_000, 300),
    order("DH-3P8XWA", [P.shirt], 189_000, 240),
    order("DH-TRIAL2", [P.vase, P.shirt, P.earbuds], null, 200),
  ];

  const sampleId = "01KB30B4C6D8E0F2G4H6J8K0M2";
  const sample: MockRequest = {
    request_id: sampleId,
    shop_id: DEMO_SHOP_ID,
    order_code: "DH-TRIAL2",
    product_id: P.vase,
    product_name: name(P.vase),
    buyer: { full_name: "Lê Thị Hoa", phone: "0901234567" },
    complaint_text: "Bình bị mẻ ở miệng khi mở hộp.",
    created_at: at(90),
    group: "physical_damage",
    wrong_item_kind: null,
    damage_location_vi: "miệng bình",
    status: "ready",
    label: null,
    trust_score: null,
    verdict: null,
    decision: null,
    frames_deleted: false,
    is_sample: true,
    scenario: "all_pass",
    assess_ready_at: null,
    log: [{ at: at(90), actor: "buyer", action: "request_created", detail_vi: "Người mua gửi yêu cầu." }],
  };
  sample.verdict = buildVerdict(sample, "all_pass");
  sample.label = sample.verdict.label;
  sample.trust_score = sample.verdict.trust_score;
  orders[2]!.active_requests[P.vase] = sampleId;

  return {
    version: 2,
    shops: [shop],
    products,
    orders,
    requests: { [sampleId]: sample },
    sessions: {},
    handoffs: {},
    uploads: {},
    lookupMisses: [],
    settings: { scenario: "all_pass", latency: "normal" },
  };
}
