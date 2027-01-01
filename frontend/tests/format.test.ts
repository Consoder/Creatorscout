import { describe, expect, it } from "vitest";
import { ago, author, CATEGORY, decided, pct, REPLY_CATEGORIES, safeUrl, words } from "@/lib/format";

describe("safeUrl", () => {
  it("follows web links only", () => {
    expect(safeUrl("https://www.wikidata.org/wiki/Q1")).toBe("https://www.wikidata.org/wiki/Q1");
    for (const u of ["javascript:alert(1)", " https://x.test", "data:text/html,x", "authors.csv, row 2", "", null, undefined]) expect(safeUrl(u)).toBeNull();
  });
});
describe("where text came from", () => {
  it("never calls template text AI, or AI text a template", () => {
    expect(author("template")).toBe("Written from a template, no AI");
    expect(author("ai:vendor/some-model:free")).toBe("Written by AI (some-model:free)");
    expect(author("ai:some-model, edited by team")).toBe("Written by AI (some-model), then edited by the team");
    expect(author(null)).toBe("");
  });
  it("describes how a category was chosen", () => {
    expect(decided("template")).toBe("Matched by a fixed rule");
    expect(decided("person:Asha Rao")).toBe("Set by Asha Rao");
    expect(decided("ai:x")).toBe("Sorted by AI (x)");
  });
});
describe("numbers and dates", () => {
  it("shows a dash when a rate cannot be worked out", () => { expect(pct(null)).toBe("–"); expect(pct(0)).toBe("0%"); expect(pct(21.64)).toBe("21.6%"); expect(pct(100)).toBe("100%"); });
  it("uses readable ages", () => {
    const now = Date.parse("2027-01-01T12:00:00Z"), at = (m: number) => ago(new Date(now - m * 60000).toISOString(), now);
    expect([at(0), at(5), at(120), at(2880)]).toEqual(["just now", "5 min ago", "2 h ago", "2 d ago"]);
  });
  it("turns keys into words", () => expect(words("science_fiction")).toBe("Science fiction"));
  it("names every reply category", () => REPLY_CATEGORIES.forEach((c) => expect(CATEGORY[c]).toBeTruthy()));
});
