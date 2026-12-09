import assert from "node:assert/strict";
import { test } from "node:test";

import {
  describeStockout,
  formatCover,
  formatDate,
  formatTrend,
  pluralise,
} from "../../medsupply/static/js/format.js";

test("stockout wording depends on how far away the stockout is", () => {
  const line = (cover) => ({ cover, stockout: "2026-12-13", usable_units: 5 });
  assert.equal(describeStockout(line(null), 14), "has no demand and holds 5 units");
  assert.equal(describeStockout(line(0.5), 14), "runs out within a day");
  assert.match(describeStockout(line(4.8), 14), /^runs out in 4 days \(/);
  assert.equal(describeStockout(line(30), 14), "lasts beyond 14 days");
});

test("trend text carries an explicit sign", () => {
  assert.equal(formatTrend(2.4), "+2.4% per day");
  assert.equal(formatTrend(-0.4), "-0.4% per day");
  assert.equal(formatTrend(0), "0.0% per day");
});

test("cover and plural helpers", () => {
  assert.equal(formatCover(null), "no demand");
  assert.equal(formatCover(4.84), "4.8 days");
  assert.equal(pluralise(1, "day"), "1 day");
  assert.equal(pluralise(2, "day"), "2 days");
});

test("dates are formatted and missing dates show a dash", () => {
  assert.match(formatDate("2026-12-09"), /2026/);
  assert.equal(formatDate(null), "—");
});
