import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { DELIVERY_ALLOWLIST, deliveryApiAllowed, deliveryPageAllowed } from "./delivery-allowlist";
import { QA_ALLOWLIST } from "./qa-allowlist";

const shared = resolve(__dirname, "../../delivery_analysis/app/delivery_allowlist.json");

describe("delivery allowlist", () => {
  it("allows /delivery and the QA pages, nothing else", () => {
    expect(deliveryPageAllowed("/delivery")).toBe(true);
    expect(deliveryPageAllowed("/qa")).toBe(true);
    expect(deliveryPageAllowed("/teams")).toBe(false);
    expect(deliveryPageAllowed("/deliveryz")).toBe(false);
  });

  it("allows the delivery api and keeps get-only paths read-only", () => {
    expect(deliveryApiAllowed("GET", "/api/delivery/incidents")).toBe(true);
    expect(deliveryApiAllowed("GET", "/api/people")).toBe(false);
    expect(deliveryApiAllowed("GET", "/api/deliveryz")).toBe(false);
    expect(deliveryApiAllowed("head", "/api/teams")).toBe(true);
    expect(deliveryApiAllowed("POST", "/api/teams")).toBe(false);
  });

  it("is the QA allowlist plus the delivery page and api", () => {
    expect(DELIVERY_ALLOWLIST).toEqual({
      ...QA_ALLOWLIST,
      pages: [...QA_ALLOWLIST.pages, "/delivery"],
      api_prefixes: [...QA_ALLOWLIST.api_prefixes, "/api/delivery"],
    });
  });

  it("refuses the traversal forms the backend refuses, encoded or not", () => {
    for (const path of [
      "/api/delivery/../people",
      "/api/delivery/..%2Fpeople",
      "/api/delivery/%2E%2E%2Fadmin/users",
      "/api/delivery//incidents",
      "/api/delivery/%2F/incidents",
      "/api/delivery\\..\\people",
      "/api/delivery/..%5Cpeople",
      "/api/delivery/%E0%A4%A",
    ]) {
      expect(deliveryApiAllowed("GET", path), path).toBe(false);
    }
  });

  it("matches the shared JSON file (delivery_allowlist.json)", () => {
    expect(DELIVERY_ALLOWLIST).toEqual(JSON.parse(readFileSync(shared, "utf8")));
  });
});
