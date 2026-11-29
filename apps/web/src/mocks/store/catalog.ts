import type { BeatCatalog, BeatParams } from "@refundguard/contracts/types";
import type { Rng } from "./rng";

/**
 * TEMPORARY (G18): the repo has no beat catalog data yet (A1/A2 own it). These three templates follow
 * docs/plan.md §3.4 so the mock can run; replace with the real catalog when A2 lands.
 */
export const MOCK_CATALOG: BeatCatalog = {
  catalog_version: "mock-1",
  default_template_ids: ["overview_fingers", "closeup_point", "side_rotate"],
  code_instruction_vi: "Viết số {code} lên giấy, đặt cạnh sản phẩm.",
  templates: [
    {
      id: "overview_fingers",
      positions: [1],
      groups: ["physical_damage", "wrong_item"],
      random_params: ["fingers", "hand_side"],
      instruction_vi: "Giơ {fingers} ngón tay bên {hand_side_vi} sản phẩm, để thấy toàn bộ sản phẩm.",
      must_see_en: "Whole product visible; a hand showing exactly {fingers} fingers on the {hand_side} side of the product.",
      measured_accuracy_pct: null,
    },
    {
      id: "closeup_point",
      positions: [2],
      groups: ["physical_damage", "wrong_item"],
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần, dùng ngón trỏ chỉ vào chỗ hỏng từ phía {point_from_vi}.",
      must_see_en: "Close-up of the damaged area with an index finger pointing at it from the {point_from}.",
      measured_accuracy_pct: null,
    },
    {
      id: "side_rotate",
      positions: [3],
      groups: ["physical_damage", "wrong_item"],
      random_params: ["rotate"],
      instruction_vi: "Xoay sản phẩm sang {rotate_vi} để thấy mặt bên, vẫn giữ chỗ hỏng trong khung.",
      must_see_en: "Same object seen from the side after rotating it to the {rotate}; the damage still in frame.",
      measured_accuracy_pct: null,
    },
  ],
};

const SIDE_VI = { left: "trái", right: "phải" } as const;
const POINT_VI = { top: "trên", left: "trái", right: "phải" } as const;

const pick = <T>(rng: Rng, xs: readonly T[]): T => xs[Math.floor(rng.next() * xs.length)]!;

export function templateFor(index: number): string {
  return MOCK_CATALOG.default_template_ids[index - 1]!;
}

/** Draws the random part of a beat; `avoid` forces at least one value to differ (attempt 2). */
export function drawParams(templateId: string, rng: Rng, avoid?: BeatParams): BeatParams {
  const t = MOCK_CATALOG.templates.find((x) => x.id === templateId)!;
  for (let tries = 0; tries < 50; tries++) {
    const p: BeatParams = {};
    for (const key of t.random_params) {
      if (key === "fingers") p.fingers = 1 + Math.floor(rng.next() * 5);
      if (key === "hand_side") p.hand_side = pick(rng, ["left", "right"] as const);
      if (key === "point_from") p.point_from = pick(rng, ["top", "left", "right"] as const);
      if (key === "rotate") p.rotate = pick(rng, ["left", "right"] as const);
    }
    if (!avoid || JSON.stringify(p) !== JSON.stringify(avoid)) return p;
  }
  throw new Error("could not draw new params");
}

export function renderInstruction(templateId: string, p: BeatParams): string {
  const t = MOCK_CATALOG.templates.find((x) => x.id === templateId)!;
  return t.instruction_vi
    .replace("{fingers}", String(p.fingers ?? ""))
    .replace("{hand_side_vi}", p.hand_side ? SIDE_VI[p.hand_side] : "")
    .replace("{point_from_vi}", p.point_from ? POINT_VI[p.point_from] : "")
    .replace("{rotate_vi}", p.rotate ? SIDE_VI[p.rotate] : "");
}

/** Vietnamese hint for a failed beat, per template (mock stand-in for the beat checker). */
export const FAIL_HINT_VI: Record<string, string> = {
  overview_fingers: "Số ngón tay chưa đúng yêu cầu. Giơ lại đúng số ngón tay.",
  closeup_point: "Chưa thấy ngón tay chỉ vào chỗ hỏng. Đưa ngón trỏ sát chỗ hỏng hơn.",
  side_rotate: "Góc nhìn chưa đổi. Xoay sản phẩm đúng hướng rồi chụp lại.",
};
