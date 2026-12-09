/**
 * Renders each dashboard section from the snapshot. Every section follows the same flow:
 * prepare rows from the snapshot, build nodes, then replace the section's children.
 */

import { chartDescription, projectionGeometry } from "./chart.js";
import { el, setChildren, svg } from "./dom.js";
import {
  describeStockout,
  formatCover,
  formatCoverShort,
  formatDate,
  formatTrend,
  formatUnits,
  pluralise,
  SEVERITY_LABELS,
  STATUS_LABELS,
  URGENCY_LABELS,
} from "./format.js";

const CHART = { width: 640, height: 280 };

/** Render every section of the dashboard from one snapshot. */
export function renderDashboard(snapshot) {
  renderKpis(snapshot.summary, snapshot.policy);
  renderForecast(snapshot.inventory, snapshot.policy);
  renderRecommendations(snapshot.recommendations);
  renderFacilities(snapshot.inventory, snapshot.policy);
  renderInventory(snapshot.inventory);
  renderExpiry(snapshot.expiry);
  renderTransfers(snapshot.transfers);
  renderProcurement(snapshot.procurement);
  renderImpact(snapshot.impact);
}

function renderKpis(summary, policy) {
  setChildren(document.getElementById("kpis"), [
    tile(summary.medicines, "Medicines tracked"),
    tile(summary.critical, `Stockout within ${policy.critical_days} days`, "critical"),
    tile(summary.expiring_soon, `Expiring within ${policy.expiry_window_days} days`, "warning"),
    tile(summary.transfers, "Transfers awaiting approval", "accent"),
  ]);
}

function renderForecast(inventory, policy) {
  const select = document.getElementById("medicine-select");
  setChildren(
    select,
    uniqueMedicines(inventory).map(([id, name]) => el("option", { value: id }, name)),
  );
  select.value = inventory[0].medicine; // the most urgent line comes first
  const show = () => showMedicine(select.value, inventory, policy);
  select.addEventListener("change", show);
  show();
}

function showMedicine(medicineId, inventory, policy) {
  const lines = inventory
    .filter((line) => line.medicine === medicineId)
    .sort((a, b) => a.facility.localeCompare(b.facility));
  const name = lines[0].medicine_name;
  const horizon = policy.projection_days;
  const geometry = projectionGeometry({
    series: lines.map((line) => ({ label: line.facility, values: line.projection })),
    width: CHART.width,
    height: CHART.height,
  });
  setChildren(document.getElementById("chart"), [
    drawChart(geometry, lines, name, horizon),
    drawLegend(lines, horizon),
  ]);
  document.getElementById("chart-summary").textContent = chartDescription(name, lines, horizon);
  setChildren(document.getElementById("chart-table"), [chartTable(lines, horizon)]);
}

function drawChart(geometry, lines, name, horizon) {
  const { x, y, yTicks, xTicks, paths, margin } = geometry;
  const shapes = [
    ...yTicks.map((tick) =>
      svg("line", { class: "grid-line", x1: margin.left, x2: CHART.width - margin.right, y1: tick.y, y2: tick.y }),
    ),
    ...yTicks.map((tick) =>
      svg("text", { x: margin.left - 6, y: tick.y + 4, "text-anchor": "end" }, tick.label),
    ),
    ...xTicks.map((tick, index) =>
      svg(
        "text",
        {
          x: tick.x,
          y: CHART.height - 10,
          "text-anchor": index === xTicks.length - 1 ? "end" : "middle",
        },
        tick.label,
      ),
    ),
    ...paths.map((path, index) => svg("path", { class: `series series-${index}`, d: path.d })),
    ...lines
      .filter((line) => line.cover !== null && line.cover <= horizon)
      .map((line) => svg("circle", { class: "marker", r: 6, cx: x(line.cover), cy: y(0) })),
  ];
  return svg(
    "svg",
    {
      class: "chart-plot",
      viewBox: `0 0 ${CHART.width} ${CHART.height}`,
      role: "img",
      "aria-labelledby": "chart-title chart-desc",
      focusable: "false",
    },
    svg("title", { id: "chart-title" }, `Projected stock of ${name} over ${horizon} days`),
    svg("desc", { id: "chart-desc" }, chartDescription(name, lines, horizon)),
    ...shapes,
  );
}

function drawLegend(lines, horizon) {
  return el(
    "ul",
    { class: "legend" },
    ...lines.map((line, index) =>
      el(
        "li",
        {},
        svg(
          "svg",
          { class: "swatch", viewBox: "0 0 28 10", "aria-hidden": "true", focusable: "false" },
          svg("line", { class: `series series-${index}`, x1: 2, x2: 26, y1: 5, y2: 5 }),
        ),
        el(
          "span",
          {},
          `Facility ${line.facility}: ${formatUnits(line.usable_units)} units, ` +
            `${line.rate.toFixed(2)} per day, ${describeStockout(line, horizon)} `,
        ),
        badge(line.status),
      ),
    ),
  );
}

function chartTable(lines, horizon) {
  const heads = ["Day", ...lines.map((line) => `Facility ${line.facility}`)];
  const rows = Array.from({ length: horizon + 1 }, (_, day) => [
    day === 0 ? "Today" : `+${day} days`,
    ...lines.map((line) => formatUnits(line.projection[day])),
  ]);
  return table("Projected stock by day, in units", heads, rows);
}

function renderRecommendations(recommendations) {
  const items = recommendations.map((rec) =>
    el(
      "li",
      { class: `rec ${rec.severity}` },
      el("p", { class: "kind" }, `${rec.kind} · ${SEVERITY_LABELS[rec.severity]}`),
      el("h3", {}, rec.title),
      el(
        "dl",
        {},
        el("dt", {}, "Why"),
        el("dd", {}, rec.why),
        el("dt", {}, "Affected"),
        el("dd", {}, rec.affected),
        el("dt", {}, "Action"),
        el("dd", {}, rec.action),
      ),
    ),
  );
  setChildren(
    document.getElementById("recommendation-list"),
    items.length ? items : [el("li", { class: "card" }, "No action is needed right now.")],
  );
}

function renderFacilities(inventory, policy) {
  const byFacility = groupBy(inventory, (line) => line.facility);
  setChildren(
    document.getElementById("facility-grid"),
    [...byFacility].map(([facility, lines]) =>
      el(
        "article",
        { class: "card facility" },
        el("h3", {}, `Facility ${facility}`),
        el("p", { class: "muted" }, countsText(lines)),
        el(
          "ul",
          {},
          ...lines.map((line) =>
            el(
              "li",
              {},
              el("span", {}, line.medicine_name),
              meter(line, policy),
              el(
                "span",
                {},
                `${formatUnits(line.usable_units)} units, ${formatCoverShort(line.cover)} days `,
                badge(line.status),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

function renderInventory(inventory) {
  setChildren(document.getElementById("inventory-table"), [
    table(
      "Stock, demand and status by facility",
      [
        "Facility",
        "Medicine",
        "Usable stock",
        "Expired",
        "Demand per day",
        "Trend",
        "Days of cover",
        "Runs out",
        "Earliest expiry",
        "Projected waste",
        "Spare above reserve",
        "Status",
      ],
      inventory.map((line) => [
        `Facility ${line.facility}`,
        line.medicine_name,
        formatUnits(line.usable_units),
        formatUnits(line.expired_units),
        line.rate.toFixed(2),
        formatTrend(line.trend_pct),
        formatCoverShort(line.cover),
        formatDate(line.stockout),
        formatDate(line.earliest_expiry),
        formatUnits(line.waste),
        formatUnits(line.spare_units),
        badge(line.status),
      ]),
    ),
  ]);
}

function renderExpiry(alerts) {
  const container = document.getElementById("expiry-table");
  setChildren(
    container,
    alerts.length
      ? [
          table(
            "Batches expiring soon, already expired, or partly wasted",
            ["Facility", "Medicine", "Batch", "Units", "Expires", "Days left", "Projected waste", "Action"],
            alerts.map((a) => [
              `Facility ${a.facility}`,
              a.medicine_name,
              a.batch_id,
              formatUnits(a.units),
              formatDate(a.expiry),
              String(a.days_left),
              formatUnits(a.waste),
              a.action,
            ]),
            { wrapLast: true },
          ),
        ]
      : [el("p", {}, "No batches are expiring soon.")],
  );
}

function renderTransfers(transfers) {
  const cards = transfers.map((t) =>
    el(
      "article",
      { class: "card transfer" },
      el("h3", {}, `${t.id}: ${t.medicine_name}, Facility ${t.source} to Facility ${t.target}`),
      el(
        "dl",
        {},
        el("dt", {}, "Units"),
        el("dd", {}, formatUnits(t.units)),
        el("dt", {}, "Distance"),
        el("dd", {}, `${t.distance_km} km, ${pluralise(t.transit_days, "day")} in transit`),
        el("dt", {}, "Arrives"),
        el("dd", {}, formatDate(t.arrival)),
        el("dt", {}, "Waste avoided"),
        el("dd", {}, `${formatUnits(t.waste_avoided)} units`),
        el("dt", {}, "Status"),
        el("dd", {}, "Pending approval"),
      ),
      el("p", { class: "muted" }, t.reason),
    ),
  );
  setChildren(
    document.getElementById("transfer-list"),
    cards.length ? cards : [el("p", {}, "No transfers are needed right now.")],
  );
}

function renderProcurement(orders) {
  const container = document.getElementById("procurement-table");
  setChildren(
    container,
    orders.length
      ? [
          table(
            "Purchase recommendations after planned transfers",
            ["Facility", "Medicine", "Units", "Order by", "Lead time", "Urgency", "Why"],
            orders.map((o) => [
              `Facility ${o.facility}`,
              o.medicine_name,
              formatUnits(o.units),
              formatDate(o.order_by),
              pluralise(o.lead_time_days, "day"),
              el("span", { class: `badge ${o.urgency}` }, URGENCY_LABELS[o.urgency]),
              o.reason,
            ]),
            { wrapLast: true },
          ),
        ]
      : [el("p", {}, "No purchases are needed right now.")],
  );
}

function renderImpact(impact) {
  setChildren(document.getElementById("impact-list"), [
    tile(`${impact.secured_by_transfer} of ${impact.at_risk_lines}`, "at-risk lines secured by transfers", "accent"),
    tile(formatUnits(impact.units_redistributed), "units proposed for redistribution", "accent"),
    tile(
      formatUnits(impact.waste_avoided_units),
      `units of waste avoided, out of ${formatUnits(impact.projected_waste_units)} projected`,
      "accent",
    ),
    tile(formatUnits(impact.units_to_order), "units to order after transfers", "accent"),
  ]);
}

function tile(value, label, tone = "") {
  return el(
    "li",
    { class: `kpi ${tone}`.trim() },
    el("span", { class: "kpi-value" }, String(value)),
    el("span", { class: "kpi-label" }, label),
  );
}

function table(caption, heads, rows, { wrapLast = false } = {}) {
  return el(
    "table",
    {},
    el("caption", {}, caption),
    el("thead", {}, el("tr", {}, ...heads.map((head) => el("th", { scope: "col" }, head)))),
    el(
      "tbody",
      {},
      ...rows.map((cells) =>
        el(
          "tr",
          {},
          ...cells.map((cell, index) =>
            index === 0
              ? el("th", { scope: "row" }, cell)
              : el("td", { class: wrapLast && index === cells.length - 1 ? "wrap" : null }, cell),
          ),
        ),
      ),
    ),
  );
}

function meter(line, policy) {
  const value = Math.min(policy.target_cover_days, line.cover ?? policy.target_cover_days);
  return el(
    "meter",
    {
      min: 0,
      max: policy.target_cover_days,
      low: policy.critical_days,
      high: policy.warning_days,
      optimum: policy.target_cover_days,
      value,
      "aria-label": `${line.medicine_name}: ${formatCover(line.cover)} of cover`,
    },
    `${formatCoverShort(line.cover)} days`,
  );
}

function badge(status) {
  return el("span", { class: `badge ${status}` }, STATUS_LABELS[status]);
}

function countsText(lines) {
  const count = (status) => lines.filter((line) => line.status === status).length;
  return `${count("critical")} critical, ${count("warning")} warning, ${count("healthy")} healthy`;
}

function uniqueMedicines(inventory) {
  const seen = new Map();
  for (const line of inventory) {
    if (!seen.has(line.medicine)) seen.set(line.medicine, line.medicine_name);
  }
  return [...seen];
}

function groupBy(items, keyOf) {
  const groups = new Map();
  for (const item of items) {
    const key = keyOf(item);
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return [...groups].sort(([a], [b]) => a.localeCompare(b));
}
