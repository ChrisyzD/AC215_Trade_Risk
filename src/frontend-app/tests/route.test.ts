import { expect, test } from "vitest";
import { route } from "../src/route";

const passes = (a: string, b: string, via: string[] = []) => route(a, b, via)?.passes.sort();

test("a lane passes the straits a ship between the two countries would", () => {
  expect(passes("QA", "JP")).toEqual(["hormuz", "malacca"]);
  expect(passes("CN", "DE")).toEqual(["malacca", "red_sea_bab_el_mandeb", "suez"]);
  expect(passes("SA", "US")).toEqual(["hormuz", "red_sea_bab_el_mandeb", "suez"]);
  expect(passes("CN", "US")).toEqual([]);                // across the Pacific to the west coast
  expect(route("MX", "US")).toMatchObject({ overland: true, passes: [] });      // over the border, not round by sea
  expect(passes("BR", "CN")).toEqual(["malacca"]);       // round the Cape
  expect(passes("UA", "EG")).toEqual(["black_sea"]);
});

test("a chokepoint the news ties to the lane is on the drawn route", () => {
  expect(passes("CN", "US", ["panama"])).toContain("panama");
  expect(passes("JP", "US", ["hormuz"])).toContain("hormuz");
});

test("no route for a home market, or a country not in the table", () => {
  expect(route("US", "US")).toBeNull();
  expect(route("US", null)).toBeNull();
  expect(route("ZZ", "US")).toBeNull();
});

test("a route starts and ends at the two countries' ports", () => {
  const r = route("QA", "JP")!;
  expect(r.points[0]).toEqual([51.6, 25.3]);
  expect(r.points[r.points.length - 1]).toEqual([139.8, 35.5]);
});
