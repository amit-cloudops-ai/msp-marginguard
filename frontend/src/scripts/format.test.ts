import { describe, expect, it } from "vitest";
import { completeManifest, formatMoney } from "./format";

describe("formatMoney", () => {
  it("keeps missing financial values visibly unknown", () => {
    expect(formatMoney(null)).toBe("—");
    expect(formatMoney(undefined)).toBe("—");
  });
  it("formats a valid INR amount", () => {
    expect(formatMoney("125000", "INR")).toContain("1,25,000");
  });
  it("does not render non-finite numbers", () => {
    expect(formatMoney("NaN", "INR")).toBe("—");
  });
});

describe("completeManifest", () => {
  it("defaults every unconfirmed source to incomplete", () => {
    expect(completeManifest({ revenue: true })).toEqual({
      revenue: true, cloud_cost: false, labour: false, other_direct_cost: false,
    });
  });
});
