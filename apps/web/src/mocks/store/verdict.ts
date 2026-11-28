import type { Verdict } from "@refundguard/contracts/types";
import accept from "../fixtures/verdicts/accept.json";
import lowConfidence from "../fixtures/verdicts/low-confidence.json";
import rejectDuplicate from "../fixtures/verdicts/reject-duplicate.json";
import reviewCodeStepFailed from "../fixtures/verdicts/review-code-step-failed.json";
import { randomId, type Rng } from "./rng";
import type { MockState, RequestRec, Scenario } from "./state";

export const VERDICT_FIXTURES = {
  accept: accept as Verdict,
  "review-code-step-failed": reviewCodeStepFailed as Verdict,
  "reject-duplicate": rejectDuplicate as Verdict,
  "low-confidence": lowConfidence as Verdict,
} as const;
export type FixtureName = keyof typeof VERDICT_FIXTURES;

/** Fixture frame ids encode step and attempt: …f0<step>0<attempt>. */
const FIXTURE_REF = /f0(\d)0(\d)$/;

/** Chooses a fixture by scenario and state. The mock never computes scores (Revision 2 §4). */
export function chooseFixture(s: MockState, r: RequestRec, scenario: Scenario): FixtureName {
  if (scenario === "duplicate") return "reject-duplicate";
  const product = s.products.find((p) => p.id === r.productId);
  if (scenario === "no_reference" || !product?.images.length) return "low-confidence";
  const latest = s.challenges.filter((c) => c.requestId === r.id).sort((a, b) => b.attemptNo - a.attemptNo)[0];
  const step0 = latest && s.steps.find((x) => x.challengeId === latest.id && x.index === 0);
  if (step0?.status === "failed") return "review-code-step-failed";
  return "accept";
}

/** Copies a fixture, patching ONLY identifiers: request_id and frame_refs → real mock frame ids. */
export function buildVerdict(s: MockState, r: RequestRec, name: FixtureName): Verdict {
  const v = structuredClone(VERDICT_FIXTURES[name]);
  v.request_id = r.id;
  const latest = s.challenges.filter((c) => c.requestId === r.id).sort((a, b) => b.attemptNo - a.attemptNo)[0];
  const steps = latest ? s.steps.filter((x) => x.challengeId === latest.id) : [];
  const frameFor = (stepIndex: number, attempt: number): string | null => {
    const step = steps.find((x) => x.index === stepIndex);
    if (!step) return null;
    const frames = s.frames.filter((f) => f.stepId === step.id && (f.hasImage || f.staticUrl));
    return (frames.find((f) => f.attemptNo === attempt) ?? frames.at(-1))?.id ?? null;
  };
  for (const sig of v.signals) {
    sig.frame_refs = sig.frame_refs.flatMap((ref) => {
      const m = FIXTURE_REF.exec(ref);
      const id = m ? frameFor(Number(m[1]), Number(m[2])) : null;
      return id ? [id] : [];
    });
  }
  return v;
}

export function materializeVerdict(s: MockState, r: RequestRec, rng: Rng): void {
  const scenario = r.scenarioAtSubmit ?? s.settings.scenario;
  r.verdictReadyAt = null;
  if (scenario === "analysis_failed") {
    r.status = "analysis_failed";
    return;
  }
  const id = randomId(rng, "vrd");
  s.verdicts.push({ id, requestId: r.id, payload: buildVerdict(s, r, chooseFixture(s, r, scenario)) });
  r.verdictId = id;
  r.status = "awaiting_review";
}
