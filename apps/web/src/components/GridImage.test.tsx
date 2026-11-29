import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GridImage } from "./GridImage";

describe("GridImage", () => {
  it("draws a 4×4 grid and highlights the referenced cell", () => {
    render(<GridImage url="http://localhost/a.jpg" alt="Nhịp 2" highlightedCells={["B1", "D4"]} />);
    const cells = screen.getAllByTestId(/^grid-cell-/);
    expect(cells).toHaveLength(16);
    expect(screen.getByTestId("grid-cell-B1")).toHaveAttribute("data-highlighted", "true");
    expect(screen.getByTestId("grid-cell-D4")).toHaveAttribute("data-highlighted", "true");
    expect(screen.getByTestId("grid-cell-A1")).toHaveAttribute("data-highlighted", "false");
    // Column B is the second from the left, row 1 is the top row.
    expect(cells.indexOf(screen.getByTestId("grid-cell-B1"))).toBe(1);
    expect(cells.indexOf(screen.getByTestId("grid-cell-D4"))).toBe(15);
  });
});
