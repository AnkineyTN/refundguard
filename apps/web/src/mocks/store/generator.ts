import type { Challenge, ChallengeStep, ProductSide, RefundReason, StepKind, StepParams } from "@refundguard/contracts/types";
import { pick, shuffle, type Rng } from "./rng";

/** Mirrors docs/05 §2 (catalog-2026-11-28). The real generator lives in services/ai. */
export const CODE_ALPHABET = "ACDEFHJKMNPRTUVWXY34679";
export const SIDES: readonly ProductSide[] = ["front", "back", "left", "right", "top", "bottom"];
const SIDE_VI: Record<ProductSide, string> = {
  front: "mặt trước",
  back: "mặt sau",
  left: "mặt bên trái",
  right: "mặt bên phải",
  top: "mặt trên",
  bottom: "mặt đáy",
};

export const REASON_POOLS: Record<RefundReason, readonly StepKind[]> = {
  damaged: ["fingers_at_defect", "defect_closeup", "side_view"],
  wrong_item: ["label_closeup", "side_view", "fingers_with_product"],
  missing_parts: ["box_contents", "shipping_label", "fingers_with_product"],
  not_as_described: ["side_view", "label_closeup", "fingers_with_product"],
};

export function timeLimitS(kind: StepKind): number {
  if (kind === "code_with_product") return 60;
  if (kind === "box_contents") return 30;
  return 20;
}

export function instructionVi(kind: StepKind, p: StepParams): string {
  switch (kind) {
    case "code_with_product":
      return `Viết mã ${p.code} lên một tờ giấy, đặt cạnh sản phẩm và chụp sao cho thấy rõ cả hai.`;
    case "fingers_with_product":
      return `Giơ ${p.fingers} ngón tay cạnh sản phẩm và chụp.`;
    case "fingers_at_defect":
      return `Giơ ${p.fingers} ngón tay ngay cạnh chỗ bị lỗi và chụp.`;
    case "defect_closeup":
      return "Chụp cận cảnh chỗ bị lỗi, giữ máy cách khoảng một gang tay.";
    case "side_view":
      return `Xoay sản phẩm, chụp ${SIDE_VI[p.side!]} của sản phẩm.`;
    case "label_closeup":
      return "Chụp cận nhãn, tem hoặc mã sản phẩm.";
    case "box_contents":
      return "Mở hộp, bày toàn bộ món bên trong ra cạnh hộp và chụp một ảnh thấy hết.";
    case "shipping_label":
      return "Chụp phiếu vận đơn dán trên hộp.";
  }
}

export function randomCode(rng: Rng): string {
  let c = "";
  for (let i = 0; i < 4; i++) c += pick(rng, CODE_ALPHABET.split(""));
  return c;
}

function paramsFor(kind: StepKind, rng: Rng, usedFingers: Set<number>, previous?: StepParams): StepParams {
  switch (kind) {
    case "code_with_product": {
      let code = randomCode(rng);
      while (code === previous?.code) code = randomCode(rng);
      return { code };
    }
    case "fingers_with_product":
    case "fingers_at_defect": {
      const options = [1, 2, 3, 4, 5].filter((n) => !usedFingers.has(n) && n !== previous?.fingers);
      const fingers = pick(rng, options.length ? options : [1, 2, 3, 4, 5].filter((n) => n !== previous?.fingers));
      usedFingers.add(fingers);
      return { fingers };
    }
    case "side_view":
      return { side: pick(rng, SIDES.filter((s) => s !== previous?.side)) };
    default:
      return {};
  }
}

function makeStep(index: number, kind: StepKind, params: StepParams): ChallengeStep {
  return { index, kind, instruction_vi: instructionVi(kind, params), params, time_limit_s: timeLimitS(kind) };
}

export function generateChallenge(reason: RefundReason, rng: Rng, seed = "mock"): Challenge {
  const used = new Set<number>();
  const kinds: StepKind[] = ["code_with_product", ...shuffle(rng, REASON_POOLS[reason])];
  return {
    schema_version: "1.0",
    challenge_version: "catalog-2026-11-28",
    seed,
    steps: kinds.map((k, i) => makeStep(i, k, paramsFor(k, rng, used))),
  };
}

/** Attempt 2: same kind, new params that differ from the previous ones. */
export function stepVariant(step: Pick<ChallengeStep, "index" | "kind" | "params">, rng: Rng): ChallengeStep {
  return makeStep(step.index, step.kind, paramsFor(step.kind, rng, new Set(), step.params));
}
