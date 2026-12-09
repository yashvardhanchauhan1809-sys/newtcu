# Project MedSupply: AI-powered medicine supply intelligence

> **Predict, plan, prevent.** Stop essential-medicine stockouts before they happen by forecasting
> shortages, finding spare stock and proposing safe transfers between healthcare facilities.

## Chosen vertical

Healthcare supply chain: the **last-mile medicine availability** problem. Medicines often exist
somewhere in the network (one facility has surplus while another is about to run out), but nobody
can see, predict or coordinate that stock in time.

## Quick start

Requires Python 3.10 or newer. The runtime has no third-party dependencies.

```bash
python -m medsupply                  # dashboard at http://127.0.0.1:8000
python -m medsupply snapshot --pretty   # the full analysis as JSON
python -m medsupply sample ./my-data    # write the simulated dataset as CSV files
```

Run the tests with `make check` (needs the dev extras: `pip install -e ".[dev]"`), or run
`python -m unittest discover -v` for the Python suite and `node --test tests/js/*.test.mjs`
for the dashboard logic. The browser tests run when Playwright and Chromium are installed.

## Use your own records

The platform works from five CSV files. Pass a folder with `--data-dir` (default: the bundled
simulated data in `medsupply/sample_data/`). Every problem is reported with its file and line.

| File | Columns |
|---|---|
| `facilities.csv` | `facility_id`, `name` |
| `medicines.csv` | `medicine_id`, `name`, `lead_time_days`, `pack_size` |
| `stock_batches.csv` | `facility_id`, `medicine_id`, `batch_id`, `units`, `expiry_date` (YYYY-MM-DD) |
| `consumption.csv` | `facility_id`, `medicine_id`, `date` (YYYY-MM-DD), `units` (one row per day) |
| `distances.csv` | `facility_a`, `facility_b`, `km` (routes not listed are treated as unreachable) |

Consumption must be complete and daily for every facility and medicine, and must end the day
before the analysis date. By default the analysis date is the day after the newest record;
override it with `--as-of YYYY-MM-DD`.

## Approach and logic

The pipeline is deterministic and explainable. Every number can be traced to the input records.

1. **Demand forecast.** Damped-trend Holt smoothing (level α = 0.4, trend β = 0.2, damping φ = 0.9)
   fitted to each facility's daily consumption. Damping stops a noisy trend from being extrapolated
   indefinitely.
2. **Predictive stockout.** Days of cover come from *usable* stock (unexpired) and the projected
   demand, so a falling or rising trend changes the stockout date. Status is **critical** at 7 days
   or less, **warning** at 14 days or less, otherwise **healthy**. A line with no demand is never
   flagged.
3. **Expiry intelligence.** Batches are consumed first-expiry-first-out. Units that forecast demand
   cannot use before expiry are projected waste. Expiring, expired and at-risk batches each get an
   action.
4. **Smart redistribution.** Each facility at risk is matched with donors that hold spare stock
   above a 14-day reserve. A transfer must respect:
   - a maximum route length of 250 km, at 300 km per day;
   - arrival before the recipient runs out of stock;
   - at least 14 days of shelf life left on arrival;
   - a vehicle capacity of 500 units per trip.

   Donors whose stock would otherwise expire are preferred, then the nearest. Every transfer is a
   **proposal with status `pending_approval`**. The software never moves stock.
5. **Procurement planning.** An order is recommended when stock after the planned transfers falls
   below the reorder point, which is the expected demand during the supplier lead time plus safety
   stock (z · σ · √lead time, σ from the forecast error). The order restores cover for the lead
   time plus 21 days, rounded up to whole packs. It is marked **expedite** when stock would run out
   before a standard delivery arrives.
6. **AI decision intelligence.** Each shortage gets three parts: **why** it may happen (current
   cover, forecast demand, any rising trend, a stockout that comes before delivery), **affected**
   facilities (and which donors supply them), and the **action** to take.

### The worked example from the brief (bundled data)

- Facility A holds 5 units of Medicine X, about **4.8 days** of cover. It is critical.
- Facility B holds 100 units of Medicine X, which is healthy, but about **39 units** would expire
  unused.
- The platform proposes transfer **T01: 16 units of Medicine X, B → A**, and flags the B stock as
  waste that the transfer partly avoids.
- Stock levels for Medicines X, Y and Z match the table in the brief at every facility.

## How the solution works

```
medsupply/
  models.py          immutable network model with validation (facilities, batches, usage, routes)
  forecast.py        damped Holt smoothing, depletion and projection
  policy.py          every business threshold in one place
  analysis.py        per-line risk status, usable stock, expiry waste and alerts
  planning.py        transfer and procurement planning under feasibility constraints
  recommendations.py plain-language why / affected / action items
  snapshot.py        one JSON-ready document for the dashboard and the API
  loader.py          CSV input with file-and-line error reporting
  sample.py          deterministic simulated dataset (and its CSV writer)
  server.py          read-only, dependency-free HTTP server with security headers
  cli.py             serve, snapshot and sample commands
  static/            accessible dashboard: HTML, CSS and ES-module JavaScript
tests/               unit, property-based, server, CLI, scenario, browser and JavaScript tests
```

`GET /api/snapshot` returns the full analysis; `GET /api/health` is a liveness probe. The
analysis runs once at start-up, so every request is answered from memory.

The dashboard separates pure logic from the page. `format.js` and `chart.js` contain functions
with no DOM access, which the Node tests cover directly. `render.js` builds every section from
the same steps, and all content is inserted as text, never as HTML.

## Quality and testing

- **Lint and types:** `ruff` (lint and format) and `mypy --strict` on the package, both clean.
- **Python tests:** unit tests for every module, randomised invariant tests over generated
  networks, validation tests, server and CLI tests, and a check that the bundled CSV files match
  the generator.
- **Coverage:** measured with `coverage`, gated at 90 % in CI.
- **Browser tests:** Playwright renders the dashboard, checks for script errors and confirms that
  the chart updates when the medicine changes.
- **Accessibility:** audited with axe-core against WCAG 2.1 A and AA in light and dark mode, with
  zero violations. It has skip links, landmarks, a 44 px touch target minimum, a visible focus
  indicator, a text description and a data table for every chart, and charts that differ by
  colour and dash pattern.
- **CI:** lint and type check, tests on Python 3.10 to 3.12, and browser tests. GitHub Actions are
  pinned to commit SHAs, and Dependabot keeps them up to date.

## Security and privacy

- Read-only: only `GET` and `HEAD` are accepted, and the server never writes data.
- Bound to `127.0.0.1` by default. Requests whose `Host` header is not a loopback name are refused,
  which blocks DNS-rebinding attacks. A warning is printed if you bind to a network address.
- Strict Content-Security-Policy and related headers. The page never uses `innerHTML`.
- No patient data is used. See `SECURITY.md` for the scope and how to report a vulnerability.

## Assumptions and limitations

- The bundled data is simulated and deterministic (`SEED = 2026`). In production the same CSV
  inputs would come from facility inventory and dispensing systems.
- Forecasts assume the recent consumption pattern continues. Outbreaks, supplier failures and
  demand shocks are not modelled, and the stock projection is only as current as the records.
- Road distances are fixed, and transit time is estimated from distance and an average speed.
- Waste avoided by a transfer is an estimate based on FEFO allocation.
- Cold-chain, controlled-substance and regulatory constraints are out of scope. They would
  become extra feasibility checks in `planning.py`.
- Stock records older than two days are flagged, and recommendations should be verified before any
  transfer or order is approved.
- The software does not authenticate users or record approvals. Those belong to the surrounding
  system.

## License

MIT. See [LICENSE](LICENSE).
