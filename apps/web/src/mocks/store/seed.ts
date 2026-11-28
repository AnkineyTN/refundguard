import { generateChallenge } from "./generator";
import { createRng } from "./rng";
import { DEFAULT_SETTINGS, type MockState, type ProductRec, type Settings } from "./state";
import { buildVerdict } from "./verdict";

export const DEMO_SELLER = {
  id: "seller_demo",
  shopName: "Cửa hàng Demo",
  shopSlug: "demo-shop",
  email: "demo@refundguard.local",
  password: "demo1234",
} as const;

function product(
  id: string,
  sku: string,
  name: string,
  description: string,
  imageCount: number,
): ProductRec {
  const slug = sku.toLowerCase();
  return {
    id,
    sellerId: DEMO_SELLER.id,
    sku,
    name,
    description,
    isActive: true,
    referenceSource: imageCount ? "pre_upload" : null,
    images: Array.from({ length: imageCount }, (_, i) => ({ id: `img_${slug}_${i + 1}`, url: `/mock-assets/${slug}-${i + 1}.svg` })),
  };
}

export const SEED_PRODUCTS: ProductRec[] = [
  product("prod_mug", "MUG-01", "Cốc sứ trắng 350ml", "Cốc sứ trắng có quai, logo shop ở đáy.", 3),
  product("prod_case", "CASE-02", "Ốp điện thoại silicon", "Ốp silicon màu xanh navy cho iPhone 15.", 3),
  product("prod_tshirt", "TSHIRT-03", "Áo thun cotton", "Áo thun cotton trắng, size M, in logo ngực trái.", 3),
  product("prod_earbud", "EARBUD-04", "Tai nghe không dây", "Tai nghe bluetooth kèm hộp sạc và cáp USB-C.", 3),
  product("prod_giftbox", "GIFTBOX-05", "Hộp quà nhiều món", "Hộp quà gồm 1 cốc, 1 khăn, 1 thiệp.", 3),
  product("prod_noref", "NOREF-06", "Bình giữ nhiệt", "Bình giữ nhiệt inox 500ml (chưa có ảnh chuẩn).", 0),
];

/**
 * Batch-alert demo data (Revision 2 §8: seed only): three MUG-01 crack claims awaiting review in the
 * last 7 days, each with a completed challenge, placeholder frames and an `accept` verdict, plus one new alert.
 */
function seedBatchAlert(s: MockState, now: number): void {
  const rng = createRng("seed-batch");
  const ids: string[] = [];
  for (let n = 0; n < 3; n++) {
    const createdAt = now - (3 - n) * 86_400_000;
    const reqId = `req_lot_${n + 1}`;
    const chlId = `chl_lot_${n + 1}`;
    ids.push(reqId);
    s.requests.push({
      id: reqId,
      code: ["HS-LT7K2Q", "HS-LT8M3R", "HS-LT9N4S"][n]!,
      sellerId: DEMO_SELLER.id,
      productId: "prod_mug",
      orderCode: `LOT-10${n + 1}`,
      email: `khach${n + 1}@example.com`,
      reason: "damaged",
      description: "Cốc bị nứt ở quai khi mở hộp.",
      status: "awaiting_review",
      trackingToken: `tok_lot_${n + 1}`,
      challengeCount: 1,
      activeChallengeId: null,
      sellerMessage: null,
      decision: null,
      createdAt,
      verdictReadyAt: null,
      scenarioAtSubmit: "all_pass",
      verdictId: `vrd_lot_${n + 1}`,
    });
    s.challenges.push({ id: chlId, requestId: reqId, attemptNo: 1, status: "completed", seed: `lot${n}`, lastActivityAt: createdAt, checks: 4 });
    const gen = generateChallenge("damaged", rng, `lot${n}`);
    for (const st of gen.steps) {
      const stepId = `stp_lot_${n + 1}_${st.index}`;
      const issuedAt = createdAt + st.index * 30_000;
      s.steps.push({
        id: stepId,
        challengeId: chlId,
        index: st.index,
        kind: st.kind,
        params: st.params,
        instructionVi: st.instruction_vi,
        timeLimitS: st.time_limit_s,
        status: "passed",
        attempts: 1,
        issuedAt,
        deadlineAt: issuedAt + st.time_limit_s * 1000,
        awaitingRetry: false,
        keepParams: false,
      });
      s.frames.push({
        id: `frm_lot_${n + 1}_${st.index}`,
        stepId,
        attemptNo: 1,
        params: st.params,
        outcome: "pass",
        hintCode: null,
        issuedAt,
        receivedAt: issuedAt + 12_000,
        captureMeta: null,
        hasImage: false,
        staticUrl: `/mock-assets/frame-${st.index}.svg`,
      });
    }
    const r = s.requests.at(-1)!;
    s.verdicts.push({ id: r.verdictId!, requestId: reqId, payload: buildVerdict(s, r, "accept") });
  }
  s.batchAlerts.push({
    id: "alert_mug_crack",
    sellerId: DEMO_SELLER.id,
    productId: "prod_mug",
    defectType: "crack_broken",
    requestIds: ids,
    windowStart: now - 7 * 86_400_000,
    status: "new",
  });
}

export function seed(settings: Settings = DEFAULT_SETTINGS, now: number = Date.now()): MockState {
  const s = seedEmpty(settings);
  seedBatchAlert(s, now);
  return s;
}

export function seedEmpty(settings: Settings = DEFAULT_SETTINGS): MockState {
  return {
    version: 3,
    settings: { ...settings },
    sellers: [{ ...DEMO_SELLER }],
    products: structuredClone(SEED_PRODUCTS),
    requests: [],
    challenges: [],
    steps: [],
    frames: [],
    verdicts: [],
    batchAlerts: [],
    rateLog: [],
    session: { buyerRequestIds: [], sellerId: null },
    lastCaptureMeta: null,
  };
}
