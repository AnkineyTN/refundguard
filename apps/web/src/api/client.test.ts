import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { createApi, unwrap } from "./client";
import { ApiError } from "./errors";
import { groupOf, mockedGroups, parseRealGroups } from "./mode";

const seen: Request[] = [];
const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  seen.length = 0;
});
afterAll(() => server.close());

const api = createApi("http://localhost");

describe("api client", () => {
  it("adds X-Requested-With only on mutations", async () => {
    server.use(
      http.get("*/api/public/config", ({ request }) => {
        seen.push(request);
        return HttpResponse.json({ demoMode: true, maxUploadBytes: 1 });
      }),
      http.post("*/api/buyer/track/exchange", ({ request }) => {
        seen.push(request);
        return HttpResponse.json({ requestCode: "HS-AAAAAA" });
      }),
    );
    await unwrap(api.GET("/api/public/config"));
    await unwrap(api.POST("/api/buyer/track/exchange", { body: { requestCode: "HS-AAAAAA", token: "t" } }));
    expect(seen[0]!.headers.get("X-Requested-With")).toBeNull();
    expect(seen[1]!.headers.get("X-Requested-With")).toBe("rg-web");
  });

  it("throws ApiError with envelope code/details", async () => {
    server.use(
      http.post("*/api/buyer/requests", () =>
        HttpResponse.json(
          { error: { code: "REQUEST_ALREADY_OPEN", message: "open", details: { requestCode: "HS-ABCDEF" } } },
          { status: 409 },
        ),
      ),
    );
    const err = await unwrap(
      api.POST("/api/buyer/requests", {
        body: { shopSlug: "s", orderCode: "ABC", email: "a@b.c", productId: "p", reason: "damaged", description: "" },
      }),
    ).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, code: "REQUEST_ALREADY_OPEN", details: { requestCode: "HS-ABCDEF" } });
  });

  it("non-JSON error becomes NETWORK_ERROR", async () => {
    server.use(http.get("*/api/public/config", () => new HttpResponse("Bad Gateway", { status: 502 })));
    await expect(unwrap(api.GET("/api/public/config"))).rejects.toMatchObject({ status: 502, code: "NETWORK_ERROR" });
  });
});

describe("mode", () => {
  it("realGroups parses VITE_API_REAL", () => {
    expect([...parseRealGroups(" buyer, seller ,nope")]).toEqual(["buyer", "seller"]);
    expect(mockedGroups(parseRealGroups("buyer"))).toEqual(["public", "seller"]);
    expect(groupOf("/api/buyer/steps/x/frames")).toBe("buyer");
    expect(groupOf("/api/health")).toBe("public");
  });
});
