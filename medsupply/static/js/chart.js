/**
 * Geometry and wording for the stock projection chart. Pure functions with no DOM access,
 * so they are unit tested in Node. render.js turns the result into SVG.
 */

import { describeStockout } from "./format.js";

const MARGIN = Object.freeze({ top: 14, right: 16, bottom: 34, left: 48 });
const Y_STEPS = 4;

/**
 * Scales and tick positions for one or more projected stock series.
 * @param {{series: Array<{label: string, values: number[]}>, width: number, height: number}} input
 */
export function projectionGeometry({ series, width, height }) {
  const days = Math.max(1, series[0].values.length - 1);
  const yMax = Math.max(1, ...series.flatMap((s) => s.values));
  const plotWidth = width - MARGIN.left - MARGIN.right;
  const plotHeight = height - MARGIN.top - MARGIN.bottom;
  const x = (day) => MARGIN.left + (day * plotWidth) / days;
  const y = (value) => MARGIN.top + plotHeight - (value * plotHeight) / yMax;
  const yTicks = Array.from({ length: Y_STEPS + 1 }, (_, step) => {
    const value = (yMax * step) / Y_STEPS;
    return { label: String(Math.round(value)), y: y(value) };
  });
  const xTicks = [];
  for (let day = 0; day <= days; day += 2) {
    xTicks.push({ label: day === 0 ? "Today" : `+${day} days`, x: x(day) });
  }
  const paths = series.map((s) => ({
    label: s.label,
    d: s.values
      .map((value, day) => `${day === 0 ? "M" : "L"}${x(day).toFixed(1)} ${y(value).toFixed(1)}`)
      .join(" "),
  }));
  return { days, x, y, yTicks, xTicks, paths, margin: MARGIN };
}

/**
 * A plain-language summary of the chart, read by screen readers and shown under the chart.
 * @param {string} medicineName
 * @param {Array<object>} lines inventory lines for one medicine, one per facility
 * @param {number} horizonDays
 */
export function chartDescription(medicineName, lines, horizonDays) {
  const parts = lines.map((line) => `Facility ${line.facility} ${describeStockout(line, horizonDays)}`);
  return `${medicineName}, projected over ${horizonDays} days: ${parts.join("; ")}.`;
}
