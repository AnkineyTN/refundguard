import { delay } from "msw";
import { set } from "idb-keyval";
import { buyerView, createRequest, exchangeToken, nextStep, rotateTrackingLink, startChallenge, submitFrame } from "../store/buyer";
import { blobStore, getState, run } from "../store";
import { between, createRng } from "../store/rng";
import { MockError } from "../store/state";
import { guard, http } from "./common";

export const buyerHandlers = [
  http.post("/api/buyer/requests", async ({ request, response }) => {
    const body = await request.json();
    return guard(response, () => response(201).json(run((s, c) => createRequest(s, body, c))));
  }),
  http.post("/api/buyer/track/exchange", async ({ request, response }) => {
    const body = await request.json();
    return guard(response, () => response(200).json(run((s) => exchangeToken(s, body))));
  }),
  http.get("/api/buyer/requests/{requestCode}", ({ params, response }) =>
    guard(response, () => response(200).json(run((s, c) => buyerView(s, params.requestCode, c)))),
  ),
  http.post("/api/buyer/requests/{requestCode}/tracking-link", ({ params, response }) =>
    guard(response, () => response(200).json(run((s, c) => rotateTrackingLink(s, params.requestCode, c)))),
  ),
  http.post("/api/buyer/requests/{requestCode}/challenges", ({ params, response }) =>
    guard(response, () => response(201).json(run((s, c) => startChallenge(s, params.requestCode, c)))),
  ),
  http.post("/api/buyer/challenges/{challengeId}/next-step", ({ params, response }) =>
    guard(response, () => response(200).json(run((s, c) => nextStep(s, params.challengeId, c)))),
  ),
  http.post("/api/buyer/steps/{stepId}/frames", async ({ params, request, response }) => {
    const form = await request.formData().catch(() => null);
    const image = form?.get("image");
    const meta = form?.get("meta");
    // Lateness is judged at arrival; the simulated AI check latency comes after.
    const latency = between(createRng(), getState().settings.checkLatencyMs);
    return guard(response, async () => {
      let outcome: ReturnType<typeof submitFrame>;
      try {
        outcome = run((s, c) =>
          submitFrame(
            s,
            params.stepId,
            {
              imageType: image instanceof Blob ? image.type : "",
              imageSize: image instanceof Blob ? image.size : 0,
              metaRaw: typeof meta === "string" ? meta : null,
            },
            c,
          ),
        );
      } catch (e) {
        if (e instanceof MockError && e.status === 422) await delay(latency);
        throw e;
      }
      if (outcome.frameId && image instanceof Blob && blobStore) await set(outcome.frameId, image, blobStore);
      await delay(latency);
      return response(200).json(outcome.result);
    });
  }),
];
