/** Formatting helpers. Pure functions, so they are unit tested without a browser. */

export const STATUS_LABELS = Object.freeze({
  critical: "Critical",
  warning: "Warning",
  healthy: "Healthy",
});

export const SEVERITY_LABELS = Object.freeze({
  critical: "Critical",
  warning: "Warning",
  info: "Information",
});

export const URGENCY_LABELS = Object.freeze({
  expedite: "Expedite",
  routine: "Routine",
});

const LONG_DATE = { day: "numeric", month: "short", year: "numeric" };

/** Format a YYYY-MM-DD string as a readable date. A missing date shows an em dash. */
export function formatDate(iso) {
  if (!iso) return "—";
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, LONG_DATE);
}

/** Days of cover as text, for sentences and cards. */
export function formatCover(days) {
  return days === null ? "no demand" : `${days.toFixed(1)} days`;
}

/** Days of cover for compact tables. An infinity sign stands for no demand. */
export function formatCoverShort(days) {
  return days === null ? "∞" : days.toFixed(1);
}

/** A demand trend with an explicit sign, such as "+2.4% per day". */
export function formatTrend(percentPerDay) {
  const sign = percentPerDay > 0 ? "+" : "";
  return `${sign}${percentPerDay.toFixed(1)}% per day`;
}

/** Whole units with thousands separators. */
export function formatUnits(value) {
  return Number(value).toLocaleString();
}

/** A count with the right noun: "1 day", "2 days". */
export function pluralise(count, singular) {
  return `${count} ${count === 1 ? singular : `${singular}s`}`;
}

/**
 * One phrase describing when a line runs out, within the projection horizon.
 * @param {{cover: number|null, stockout: string|null, usable_units: number}} line
 * @param {number} horizonDays
 */
export function describeStockout(line, horizonDays) {
  if (line.cover === null) return `has no demand and holds ${formatUnits(line.usable_units)} units`;
  if (line.cover < 1) return "runs out within a day";
  if (line.cover <= horizonDays) {
    return `runs out in ${Math.floor(line.cover)} days (${formatDate(line.stockout)})`;
  }
  return `lasts beyond ${horizonDays} days`;
}
