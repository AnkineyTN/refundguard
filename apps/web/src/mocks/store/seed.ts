import { buildBeats } from "./catalog";
import type { Rng } from "./rng";
import { iso, type MockOrder, type MockProduct, type MockRequest, type MockSession, type MockShop, type MockState } from "./state";
import { buildVerdict } from "./verdict";

export const DEMO_SHOP_ID = "k7m4q2xa";
export const DEMO_LOGIN = { phone: "0912345678", password: "demo1234" } as const;

const P = {
  vase: "01KB2X9R4M7P3Q5S8T2V6W0YZA",
  bowls: "01KB2X9T6N8Q4R6S9V3W7X1YZB",
  shirt: "01KB2XA1B2C3D4E5F6G7H8J9KM",
  earbuds: "01KB2XB3C5D7E9F1G3H5J7K9MN",
  cup: "01KB2XC4D6E8F0G2H4J6K8M0NP",
  /** In no order, so the seller can still edit and delete it. */
  plate: "01KB2XD5E7F9G1H3J5K7M9N1PQ",
} as const;

const imgs = (prefix: string, ids: string[]) => ids.map((image_id, i) => ({ image_id, path: `/mock-assets/${prefix}-${i + 1}.svg` }));

/** Fixed randomness so the seeded sample looks the same on every reset. */
const seedRng: Rng = { next: () => 0.25 };

/**
 * Demo data: one shop, 6 products, 4 orders. Every order has different products on its lines (T03); DH-CUP2X2 sells
 * 2 cups on its first line; DH-TRIAL2 has one line already claimed by a sample request, so it has_requests. Five
 * products are in use; "Đĩa gốm men ngọc" is in no order (in_use: false).
 */
export function seedState(now: number): MockState {
  const at = (minAgo: number) => iso(now - minAgo * 60_000);
  const shop: MockShop = {
    shop_id: DEMO_SHOP_ID,
    shop_name: "Gốm Lan Bát Tràng",
    full_name: "Nguyễn Thị Lan",
    phone: DEMO_LOGIN.phone,
    email: "lan.gombattrang@example.com",
    password: DEMO_LOGIN.password,
    is_demo: true,
    failed_logins: [],
  };
  const product = (product_id: string, name: string, price_vnd: number, images: MockProduct["images"]): MockProduct => ({
    product_id,
    shop_id: DEMO_SHOP_ID,
    name,
    price_vnd,
    images,
    created_at: at(600),
    is_sample: true,
  });
  const products = [
    product(P.vase, "Bình gốm men lam", 850_000, imgs("mug-01", ["01KB2X8M1C3D5F7H9J2K4M6N8P", "01KB2X8M1C3D5F7H9J2K4M6N8Q"])),
    product(P.bowls, "Bộ 6 chén men rạn", 500_000, imgs("giftbox-05", ["01KB2X8N2D4E6G8J0K3M5N7P9Q"])),
    product(P.shirt, "Áo thun cotton xanh", 189_000, imgs("tshirt-03", ["01KB2X8P3E5F7H9K1M4N6P8R0S", "01KB2X8P3E5F7H9K1M4N6P8R0T"])),
    product(P.earbuds, "Tai nghe không dây", 650_000, imgs("earbud-04", ["01KB2X8Q4F6G8J0M2N5P7Q9S1T"])),
    product(P.cup, "Cốc gốm men lam", 120_000, imgs("mug-01", ["01KB2X8R5G7H9K1M3P6Q8R0T2V"])),
    product(P.plate, "Đĩa gốm men ngọc", 280_000, imgs("giftbox-05", ["01KB2X8S6H8J0K2M4Q7R9S1V3W"])),
  ];
  const byId = (id: string) => products.find((p) => p.product_id === id)!;
  /** Lines are [product_id, quantity]; a product appears once per order. */
  const order = (order_code: string, lines: [string, number][], minAgo: number): MockOrder => {
    const items = lines.map(([product_id, quantity], i) => {
      const p = byId(product_id);
      return { item_id: `i${i + 1}`, product_id, product_name: p.name, price_vnd: p.price_vnd, quantity, line_value_vnd: p.price_vnd * quantity };
    });
    return {
      shop_id: DEMO_SHOP_ID,
      order_code,
      items,
      order_value_vnd: items.reduce((sum, i) => sum + i.line_value_vnd, 0),
      created_at: at(minAgo),
      is_trial: false,
      has_requests: false,
      active_requests: {},
    };
  };
  const orders = [
    order("DH-7K2Q9M", [[P.vase, 1], [P.bowls, 1]], 300),
    order("DH-3P8XWA", [[P.shirt, 1]], 240),
    order("DH-CUP2X2", [[P.cup, 2], [P.earbuds, 1]], 220),
    order("DH-TRIAL2", [[P.vase, 1], [P.shirt, 1], [P.earbuds, 1]], 200),
  ];

  // Sample request on line i1 of DH-TRIAL2, already assessed (all beats passed).
  const trial = orders[3]!;
  const sampleId = "01KB30B4C6D8E0F2G4H6J8K0M2";
  const line = trial.items[0]!;
  const sample: MockRequest = {
    request_id: sampleId,
    shop_id: DEMO_SHOP_ID,
    order_code: trial.order_code,
    buyer: { full_name: "Lê Thị Hoa", email: "hoa.le@example.com" },
    created_at: at(90),
    items: [
      {
        ...line,
        item_label: line.product_name,
        complaint_text: "Bình bị mẻ ở miệng khi mở hộp.",
        group: "physical_damage",
        wrong_item_kind: null,
        damage_location_vi: "miệng bình",
        product_mismatch: false,
        label: null,
        trust_score: null,
        verdict: null,
        decision: null,
      },
    ],
    status: "ready",
    frames_deleted: false,
    is_sample: true,
    scenario: "all_pass",
    assess_ready_at: null,
    log: [{ at: at(90), actor: "buyer", action: "request_created", detail_vi: "Người mua gửi yêu cầu." }],
  };
  const session: MockSession = { request_id: sampleId, dev: "seeded", expires_at: now - 60 * 60_000, beats: buildBeats([{ item_id: line.item_id, wrong_item_kind: null }], seedRng) };
  for (const b of session.beats) b.status = "passed";
  const item = sample.items[0]!;
  item.verdict = buildVerdict(sample, item, session, products, "all_pass");
  item.label = item.verdict.label;
  item.trust_score = item.verdict.trust_score;
  trial.active_requests[line.item_id] = sampleId;
  trial.has_requests = true;

  return {
    version: 4,
    shops: [shop],
    products,
    orders,
    requests: { [sampleId]: sample },
    sessions: { [sampleId]: session },
    handoffs: {},
    uploads: {},
    lookupMisses: [],
    settings: { scenario: "all_pass", latency: "normal" },
  };
}
