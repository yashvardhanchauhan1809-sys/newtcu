import assert from "node:assert/strict";
import { test } from "node:test";

import { chartDescription, projectionGeometry } from "../../medsupply/static/js/chart.js";

const WIDTH = 640;
const HEIGHT = 280;

test("the horizontal scale starts at today and ends at the last day", () => {
  const geometry = projectionGeometry({
    series: [{ label: "A", values: [5, 4, 3, 2, 1, 0] }],
    width: WIDTH,
    height: HEIGHT,
  });
  assert.equal(geometry.days, 5);
  assert.equal(geometry.x(0), geometry.margin.left);
  assert.equal(geometry.x(geometry.days), WIDTH - geometry.margin.right);
  assert.equal(geometry.xTicks[0].label, "Today");
});

test("zero stock sits on the x-axis and the vertical scale is labelled", () => {
  const geometry = projectionGeometry({
    series: [{ label: "A", values: [8, 0] }],
    width: WIDTH,
    height: HEIGHT,
  });
  assert.equal(geometry.y(0), HEIGHT - geometry.margin.bottom);
  assert.equal(geometry.yTicks.length, 5);
  assert.equal(geometry.yTicks.at(-1).label, "8");
});

test("each series becomes an SVG path that starts with a move", () => {
  const geometry = projectionGeometry({
    series: [
      { label: "A", values: [1, 2] },
      { label: "B", values: [3, 3] },
    ],
    width: WIDTH,
    height: HEIGHT,
  });
  assert.equal(geometry.paths.length, 2);
  for (const path of geometry.paths) assert.match(path.d, /^M/);
});

test("the chart description names the medicine and every facility", () => {
  const text = chartDescription(
    "Medicine X",
    [
      { facility: "A", usable_units: 5, cover: 4.8, stockout: "2026-12-13" },
      { facility: "B", usable_units: 100, cover: null, stockout: null },
    ],
    14,
  );
  assert.match(text, /^Medicine X, projected over 14 days: Facility A runs out in 4 days/);
  assert.match(text, /Facility B has no demand/);
  assert.doesNotMatch(text, /undefined/);
});
