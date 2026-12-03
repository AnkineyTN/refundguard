import type { RequestDetail, RequestItemView, RequestLabel, SignalKey, SignalStatus } from "@refundguard/contracts/types";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VerdictSummary } from "./VerdictSummary";
import trusted from "../../../../../contracts/examples/valid/request_detail.trusted.json";
import notVerifiable from "../../../../../contracts/examples/valid/request_detail.not-verifiable.json";

const first = (d: unknown) => (d as RequestDetail).items[0]!;

describe("VerdictSummary", () => {
  it("shows label, score, 6 signals and the suggested action of one item", () => {
    const item = first(trusted);
    render(<VerdictSummary item={item} />);
    expect(screen.getByTestId("label-badge")).toHaveTextContent(`Đáng tin · ${item.trust_score}`);
    expect(screen.getAllByTestId(/^signal-/)).toHaveLength(6);
    expect(screen.getByText("Đề xuất: hoàn tiền")).toBeInTheDocument();
  });

  it("not_photo_verified shows no score", () => {
    render(<VerdictSummary item={first(notVerifiable)} />);
    expect(screen.getByTestId("label-badge")).toHaveTextContent(/^Chưa xác thực bằng ảnh$/);
    expect(screen.queryAllByTestId(/^signal-/)).toHaveLength(0);
  });

  describe("label reason line (F9)", () => {
    const Q1 = "Chưa xác nhận được lời khiếu nại qua ảnh, nên chưa thể đánh giá là đáng tin.";
    const Q2 = "Ảnh không khớp với lời khiếu nại.";
    const Q3 = "Chưa xác nhận được sản phẩm khác với ảnh gốc, nên chưa thể đánh giá là đáng tin.";

    /** The trusted example turned into an item with the given label, score, group and signal statuses. */
    function make(
      label: RequestLabel,
      score: number,
      signals: Partial<Record<SignalKey, SignalStatus>>,
      group: "physical_damage" | "wrong_item" = "physical_damage",
      hardRules = false,
    ): RequestItemView {
      const base = first(trusted);
      return {
        ...base,
        label,
        trust_score: score,
        classification: { ...base.classification, group },
        verdict: {
          ...base.verdict!,
          hard_rules: hardRules ? [{ code: "challenge_failed", message_vi: "Không đáp ứng thử thách." }] : [],
          signals: base.verdict!.signals.map((s) => ({ ...s, status: signals[s.key] ?? "pass" })),
        },
      };
    }

    it("need_more_evidence, 83, claim_match unclear: sentence 1", () => {
      render(<VerdictSummary item={make("need_more_evidence", 83, { claim_match: "unclear" })} />);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q1);
    });

    it("suspected_fake, 85, claim_match fail: sentence 2", () => {
      render(<VerdictSummary item={make("suspected_fake", 85, { claim_match: "fail" })} />);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q2);
    });

    it("wrong_item, need_more_evidence, 82, claim_match pass, reference_match unclear: sentence 3", () => {
      render(<VerdictSummary item={make("need_more_evidence", 82, { reference_match: "unclear" }, "wrong_item")} />);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q3);
    });

    it("wrong_item with reference_match fail also gets sentence 3", () => {
      render(<VerdictSummary item={make("suspected_fake", 90, { reference_match: "fail" }, "wrong_item")} />);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q3);
    });

    it("physical_damage with only reference_match unclear: no line", () => {
      render(<VerdictSummary item={make("need_more_evidence", 82, { reference_match: "unclear" })} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
    });

    it("trusted, 90: no line", () => {
      render(<VerdictSummary item={make("trusted", 90, { claim_match: "unclear" })} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
    });

    it("need_more_evidence, 70: no line", () => {
      render(<VerdictSummary item={make("need_more_evidence", 70, { claim_match: "unclear" })} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
    });

    it("the threshold 80 itself counts", () => {
      render(<VerdictSummary item={make("need_more_evidence", 80, { claim_match: "unclear" })} />);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q1);
    });

    it("claim_match unclear and reference_match unclear: only sentence 1", () => {
      render(<VerdictSummary item={make("need_more_evidence", 83, { claim_match: "unclear", reference_match: "unclear" }, "wrong_item")} />);
      expect(screen.getAllByTestId("label-reason")).toHaveLength(1);
      expect(screen.getByTestId("label-reason")).toHaveTextContent(Q1);
    });

    it("a hard rule with every signal passing: no line, hard_rules already show", () => {
      render(<VerdictSummary item={make("suspected_fake", 88, {}, "physical_damage", true)} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
      expect(screen.getByText("Không đáp ứng thử thách.")).toBeInTheDocument();
    });

    it("another failed signal (not claim_match): no line", () => {
      render(<VerdictSummary item={make("suspected_fake", 88, { same_object: "fail" })} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
    });

    it("not_photo_verified without a score: no line", () => {
      render(<VerdictSummary item={first(notVerifiable)} />);
      expect(screen.queryByTestId("label-reason")).toBeNull();
    });
  });
});
