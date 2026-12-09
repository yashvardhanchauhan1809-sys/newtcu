/** Entry point: load the analysis once, then render every section. */

import { formatDate } from "./format.js";
import { renderDashboard } from "./render.js";

const status = document.getElementById("status");

async function load() {
  try {
    const response = await fetch("/api/snapshot", { headers: { Accept: "application/json" } });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const snapshot = await response.json();
    renderDashboard(snapshot);
    status.textContent = `Simulated data as of ${formatDate(snapshot.as_of)}.`;
  } catch (error) {
    status.textContent = "Could not load data. Reload the page to try again.";
    status.classList.add("error");
    console.error("MedSupply: could not load the analysis", error);
  }
}

load();
