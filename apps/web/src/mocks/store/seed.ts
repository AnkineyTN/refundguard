import { DEFAULT_SETTINGS, type MockState, type ProductRec, type Settings } from "./state";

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

export function seed(settings: Settings = DEFAULT_SETTINGS): MockState {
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
