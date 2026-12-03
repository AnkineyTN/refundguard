import type { BeatCatalog, BeatParams, BeatTemplate, ItemId, SignalKey, WrongItemKind } from "@refundguard/contracts/types";
import type { Rng } from "./rng";
import type { MockBeat } from "./state";

/**
 * Copy of services/ai/app/challenge/catalog.json (catalog-2026-12-03c) so the mock shows the same sentences as the
 * real challenge builder. The web app never imports services/ai; update this copy when the catalog changes.
 */
export const MOCK_CATALOG: BeatCatalog = {
  catalog_version: "catalog-2026-12-03c",
  code_instruction_vi: "Viết số {code} lên một tờ giấy và đặt tờ giấy trong khung.",
  templates: [
    {
      id: "overview_fingers",
      role: "overview",
      wrong_item_kind: null,
      random_params: ["fingers", "hand_side"],
      instruction_vi: "Đặt {product_names} trong khung, giơ {fingers} ngón tay ở bên {hand_side_vi}.",
      must_see_en: "Overview shot. Every requested item is inside the frame at the same time, and a hand next to them shows exactly the requested number of fingers, on the requested side of the items: left or right of the items as seen from the camera (the left of the image is left). Two units of one product count as two separate objects, so all of them must be in the frame.",
      measured_accuracy_pct: null,
    },
    {
      id: "closeup_point",
      role: "closeup",
      wrong_item_kind: null,
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần {product_name}, đặt đầu ngón trỏ sát cạnh {damage_location_vi} (không che nó), từ {point_from_vi}.",
      must_see_en: "Close-up of one item. One index fingertip is right next to the spot the buyer complains about, without covering it, coming from the requested direction; the spot is sharp and fully visible.",
      measured_accuracy_pct: null,
    },
    {
      id: "closeup_whole_item_color",
      role: "closeup",
      wrong_item_kind: "color",
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần {product_name}, đặt đầu ngón trỏ sát cạnh sản phẩm từ {point_from_vi}, để thấy rõ màu sản phẩm.",
      must_see_en: "Close-up of the whole item, sharp, its color and shape clearly visible. One index fingertip is right next to the item, coming from the requested edge of the frame.",
      measured_accuracy_pct: null,
    },
    {
      id: "closeup_whole_item",
      role: "closeup",
      wrong_item_kind: "model",
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần {product_name}, đặt đầu ngón trỏ sát cạnh sản phẩm từ {point_from_vi}, để thấy rõ cả sản phẩm.",
      must_see_en: "Close-up of the whole item, sharp, its color and shape clearly visible. One index fingertip is right next to the item, coming from the requested edge of the frame.",
      measured_accuracy_pct: null,
    },
    {
      id: "size_label",
      role: "closeup",
      wrong_item_kind: "size",
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần nhãn cỡ của {product_name}, dùng ngón trỏ chỉ vào nhãn từ {point_from_vi}, để đọc rõ chữ trên nhãn.",
      must_see_en: "Close-up of the size label (tag, sticker or printed size mark) of one item. Its text is sharp enough to read, so the checker can report it in label_text, and an index finger points at the label from the requested direction.",
      measured_accuracy_pct: null,
    },
    {
      id: "rotate_view",
      role: "rotate",
      wrong_item_kind: null,
      random_params: ["rotate"],
      instruction_vi: "Nhấc {product_name} lên và nghiêng sang {rotate_vi} để thấy thân hoặc đáy, vẫn giữ {damage_location_vi} trong khung.",
      must_see_en: "Change of angle. The item is lifted and tilted toward the requested side, so its perspective differs clearly from the overview and the closeup (more of the body, base or inside shows). A hand holds it. It is the same object, and the spot the buyer complains about stays in the frame.",
      measured_accuracy_pct: null,
    },
    {
      id: "extra_same_object",
      role: "extra",
      wrong_item_kind: null,
      random_params: ["fingers", "hand_side"],
      instruction_vi: "Để cả {product_name} trong khung, thấy rõ {damage_location_vi}, giơ {fingers} ngón tay bên {hand_side_vi}.",
      must_see_en: "Extra shot in one continuous scene. The whole item is inside the frame, none of it cut by the edge. For a damage complaint, the damaged spot is also clearly visible on the item in the same frame. A hand next to the item shows exactly the requested number of fingers, on the requested side of the item: left or right as seen from the camera (the left of the image is left). It must be the same physical object as in the closeup.",
      measured_accuracy_pct: null,
      target_signal: "same_object",
    },
    {
      id: "extra_damage_angle",
      role: "extra",
      wrong_item_kind: null,
      random_params: ["rotate"],
      instruction_vi: "Nhấc {product_name} lên và nghiêng sang {rotate_vi} để thấy {damage_location_vi} từ một góc khác, vẫn giữ vật trong khung.",
      must_see_en: "Extra shot of the damage from another angle. The item is lifted and tilted toward the requested side, so its perspective differs clearly from the closeup (more of the body, base or inside shows). A hand holds it. It is still the same physical object, and the spot the buyer complains about stays in the frame.",
      measured_accuracy_pct: null,
      target_signal: "damage_consistency",
    },
    {
      id: "extra_reference_view",
      role: "extra",
      wrong_item_kind: null,
      random_params: ["fingers", "hand_side"],
      instruction_vi: "Quay mặt có logo hoặc nhãn của {product_name} về phía máy, để cả sản phẩm trong khung, giơ {fingers} ngón tay bên {hand_side_vi}.",
      must_see_en: "Extra shot of the item with the side that has its logo or label turned toward the camera. A hand next to the item shows exactly the requested number of fingers, on the requested side of the item: left or right as seen from the camera (the left of the image is left).",
      measured_accuracy_pct: null,
      target_signal: "reference_match",
    },
    {
      id: "extra_claim_point",
      role: "extra",
      wrong_item_kind: null,
      random_params: ["point_from"],
      instruction_vi: "Đưa máy lại gần {product_name}, đặt đầu ngón trỏ sát cạnh {damage_location_vi} (không che nó), từ {point_from_vi}.",
      must_see_en: "Extra close shot. One index fingertip is right next to the spot the buyer complains about, without covering it, coming from the requested direction; the spot is sharp and fully visible.",
      measured_accuracy_pct: null,
      target_signal: "claim_match",
    },
  ]
};

const HAND_SIDE_VI = { left: "trái", right: "phải" } as const;
const POINT_FROM_VI = { top: "mép trên khung hình", left: "mép trái khung hình", right: "mép phải khung hình" } as const;
const ROTATE_VI = { left: "trái", right: "phải" } as const;
const DEFAULT_LOCATION_VI = "chỗ bạn khiếu nại";

const pick = <T>(rng: Rng, xs: readonly T[]): T => xs[Math.floor(rng.next() * xs.length)]!;

export function template(id: string): BeatTemplate {
  return MOCK_CATALOG.templates.find((t) => t.id === id)!;
}

/**
 * The template of a role: the one for the item's wrong_item_kind if any, else the role's default. A closeup of an item
 * with no damage location (and no kind) is the whole-item one, like closeup_template() in services/ai (F10).
 */
export function templateFor(role: MockBeat["role"], kind: WrongItemKind | null = null, hasLocation = true): string {
  const ofRole = MOCK_CATALOG.templates.filter((t) => t.role === role);
  const byKind = ofRole.find((t) => kind !== null && t.wrong_item_kind === kind);
  if (byKind) return byKind.id;
  if (role === "closeup" && !hasLocation) return "closeup_whole_item";
  return ofRole.find((t) => t.wrong_item_kind === null)!.id;
}

/** (P1) The extra template aimed at a signal (code maps the weakest signal to it, docs/contracts/ai.md §6a). */
export function extraTemplateFor(signal: SignalKey): string | null {
  return MOCK_CATALOG.templates.find((t) => t.role === "extra" && t.target_signal === signal)?.id ?? null;
}

/** Draws the random part of a beat; `avoid` forces at least one value to differ (attempt 2). */
export function drawParams(templateId: string, rng: Rng, avoid?: BeatParams): BeatParams {
  const t = template(templateId);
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

const joinNames = (names: string[]) => (names.length <= 1 ? names.join("") : `${names.slice(0, -1).join(", ")} và ${names[names.length - 1]}`);

/** Same single-pass substitution as services/ai/app/challenge/wording.py. */
export function renderInstruction(templateId: string, p: BeatParams, labels: string[], damageLocation: string | null): string {
  const values: Record<string, string> = {
    fingers: String(p.fingers ?? ""),
    hand_side_vi: p.hand_side ? HAND_SIDE_VI[p.hand_side] : "",
    point_from_vi: p.point_from ? POINT_FROM_VI[p.point_from] : "",
    rotate_vi: p.rotate ? ROTATE_VI[p.rotate] : "",
    damage_location_vi: damageLocation?.trim() || DEFAULT_LOCATION_VI,
    product_name: labels[0] ?? "sản phẩm này",
    product_names: joinNames(labels),
  };
  return template(templateId).instruction_vi.replace(/\{([^{}]*)\}/g, (_, k: string) => values[k] ?? "");
}

/**
 * Beats for n units to photograph (docs/contracts/api.md §6 "Luồng chụp"): groups of at most 4 in request order,
 * one overview then one closeup per unit for each group, then one rotate beat for a unit picked at random.
 * ceil(n/4) + n + 1 beats.
 */
export function buildBeats(
  units: { item_id: ItemId; wrong_item_kind: WrongItemKind | null; damage_location_vi?: string | null }[],
  rng: Rng,
): MockBeat[] {
  const beats: Omit<MockBeat, "index">[] = [];
  for (let g = 0; g < units.length; g += 4) {
    const group = units.slice(g, g + 4);
    beats.push({ role: "overview", template_id: templateFor("overview"), item_ids: group.map((u) => u.item_id), status: "pending", attempts: [], retry: null, busy_used: false });
    for (const u of group) {
      beats.push({ role: "closeup", template_id: templateFor("closeup", u.wrong_item_kind, u.damage_location_vi === undefined || !!u.damage_location_vi?.trim()), item_ids: [u.item_id], status: "pending", attempts: [], retry: null, busy_used: false });
    }
  }
  const rotated = pick(rng, units);
  beats.push({ role: "rotate", template_id: templateFor("rotate"), item_ids: [rotated.item_id], status: "pending", attempts: [], retry: null, busy_used: false });
  return beats.map((b, i) => ({ ...b, index: i + 1 }));
}

/** Vietnamese hint for a failed beat, per template (mock stand-in for the beat checker). */
export const FAIL_HINT_VI: Record<string, string> = {
  overview_fingers: "Số ngón tay chưa đúng yêu cầu. Giơ lại đúng số ngón tay.",
  closeup_point: "Chưa thấy ngón tay chỉ vào chỗ hỏng. Đưa ngón trỏ sát chỗ hỏng hơn.",
  closeup_whole_item: "Chưa thấy ngón trỏ vào từ đúng mép khung hình. Đưa ngón trỏ sát cạnh sản phẩm từ đúng mép theo hướng dẫn.",
  closeup_whole_item_color: "Chưa thấy ngón trỏ vào từ đúng mép khung hình. Đưa ngón trỏ sát cạnh sản phẩm từ đúng mép theo hướng dẫn.",
  size_label: "Chưa đọc được nhãn cỡ. Đưa máy lại gần nhãn hơn.",
  rotate_view: "Góc nhìn chưa đổi. Xoay sản phẩm đúng hướng rồi chụp lại.",
  extra_same_object: "Chưa thấy cả sản phẩm và số ngón tay trong cùng khung. Lùi máy ra rồi chụp lại.",
  extra_damage_angle: "Góc nhìn chưa đổi hoặc chỗ hỏng ra khỏi khung. Nghiêng sản phẩm đúng hướng rồi chụp lại.",
  extra_reference_view: "Chưa thấy mặt có logo hoặc nhãn. Quay mặt đó về phía máy rồi chụp lại.",
  extra_claim_point: "Chưa thấy ngón trỏ chỉ vào đúng chỗ khiếu nại. Đưa máy lại gần hơn.",
};
