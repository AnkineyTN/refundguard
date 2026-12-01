import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CaptureIntro } from "./CaptureIntro";

const intro = (claimed: { product_name: string; quantity: number }[], items: { item_label: string; quantity: number }[] = []) => (
  <CaptureIntro claimed={claimed} items={items} beats={3} onStart={vi.fn()} pending={false} error={null} resuming={false} />
);

describe("CaptureIntro", () => {
  it("names the lines just sent as 'Tên x số lượng' and says one unit is enough when one is bought in quantity", () => {
    render(
      intro(
        [
          { product_name: "Cốc gốm men lam", quantity: 3 },
          { product_name: "Tai nghe không dây", quantity: 1 },
        ],
        [
          { item_label: "Cốc gốm men lam", quantity: 3 },
          { item_label: "Tai nghe không dây", quantity: 1 },
        ],
      ),
    );
    expect(screen.getByTestId("claimed-items")).toHaveTextContent("Cốc gốm men lam x3");
    expect(screen.getByTestId("claimed-items")).toHaveTextContent("Tai nghe không dây x1");
    expect(screen.getByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).toBeInTheDocument();
  });

  it("leaves the sentence out when every line has quantity 1, or when there are no lines", () => {
    const { rerender } = render(intro([{ product_name: "Cốc gốm men lam", quantity: 1 }], [{ item_label: "Cốc gốm men lam", quantity: 1 }]));
    expect(screen.queryByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).not.toBeInTheDocument();
    rerender(intro([]));
    expect(screen.queryByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).not.toBeInTheDocument();
  });

  it("takes the sentence from the session items, not from the lines just sent (router state lost on a phone)", () => {
    render(intro([], [{ item_label: "Cốc gốm men lam", quantity: 3 }]));
    expect(screen.queryByTestId("claimed-items")).not.toBeInTheDocument();
    expect(screen.getByText("Mỗi sản phẩm chỉ cần chụp một chiếc.")).toBeInTheDocument();
  });
});
