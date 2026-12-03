import { describe, expect, it } from "vitest";
import { MOCK_CATALOG, buildBeats, renderInstruction, templateFor } from "./catalog";
import { createRng } from "./rng";

// The mock catalog is a copy of services/ai/app/challenge/catalog.json: these are the sentences of F10.
describe("mock catalog, whole-item close-up and frame-edge directions", () => {
  it("has the version of this change", () => {
    expect(MOCK_CATALOG.catalog_version).toBe("catalog-2026-12-03c");
  });

  it("reads the color sentence like the real builder, with an edge of the frame", () => {
    expect(renderInstruction("closeup_whole_item_color", { point_from: "top" }, ["Bút highlight"], null)).toBe(
      "Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ mép trên khung hình, để thấy rõ màu sản phẩm.",
    );
  });

  it("never says color for the other whole-item sentence", () => {
    const text = renderInstruction("closeup_whole_item", { point_from: "left" }, ["Bút highlight"], null);
    expect(text).toBe("Đưa máy lại gần Bút highlight, đặt đầu ngón trỏ sát cạnh sản phẩm từ mép trái khung hình, để thấy rõ cả sản phẩm.");
    expect(text).not.toContain("màu");
  });

  it("names the frame edge in every direction of every template that has {point_from_vi}", () => {
    const edges = { top: "mép trên khung hình", left: "mép trái khung hình", right: "mép phải khung hình" } as const;
    for (const t of MOCK_CATALOG.templates.filter((x) => x.instruction_vi.includes("{point_from_vi}"))) {
      for (const [dir, edge] of Object.entries(edges)) {
        const text = renderInstruction(t.id, { point_from: dir as keyof typeof edges }, ["Chén sứ"], "vết mẻ ở miệng chén");
        expect(text, t.id).toContain(`từ ${edge}`);
        expect(text).not.toContain("phía trên");
      }
    }
  });

  it("picks the closeup template like closeup_template() of the AI service", () => {
    expect(templateFor("closeup", "color")).toBe("closeup_whole_item_color");
    expect(templateFor("closeup", "color", false)).toBe("closeup_whole_item_color");
    expect(templateFor("closeup", "model")).toBe("closeup_whole_item");
    expect(templateFor("closeup", "size", false)).toBe("size_label");
    expect(templateFor("closeup", null, true)).toBe("closeup_point");
    expect(templateFor("closeup", null, false)).toBe("closeup_whole_item");
    expect(templateFor("rotate", null, false)).toBe("rotate_view");
  });

  it("builds the beats of a color complaint with no location on the whole-item template", () => {
    const beats = buildBeats(
      [
        { item_id: "i1", wrong_item_kind: "color", damage_location_vi: null },
        { item_id: "i2", wrong_item_kind: null, damage_location_vi: "miệng bình" },
        { item_id: "i3", wrong_item_kind: null, damage_location_vi: null },
      ],
      createRng("f10"),
    );
    expect(beats.filter((b) => b.role === "closeup").map((b) => b.template_id)).toEqual([
      "closeup_whole_item_color",
      "closeup_point",
      "closeup_whole_item",
    ]);
  });
});
