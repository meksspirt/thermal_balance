# Thermal Balance v3.0.1

Patch release updating the built-in Lovelace card to surface full v3.0 telemetry, reconcile every heat-balance term, adapt tiles seasonally, add zoom to the 24h trend chart, and bust browser/mobile JS caches automatically across upgrades.

## What's Changed

- **Automatic JS cache busting (`__init__.py`)**: `add_extra_js_url` now appends `?v=<manifest.version>` to `/thermal_balance/thermal-balance-card.js`, so browsers and Home Assistant companion apps load the updated card immediately after HACS upgrades (static file serving remains at the unversioned path).
- **Reconciled heat fluxes in `Ventilation & Heat Exchange`**:
  - Closed-window AIM-2 **Infiltration** (`p_vent_w` + `infiltration_ach` ACH) is now displayed instead of a hardcoded `Closed (0 W)` / `Off`.
  - Added **Internal** (`p_internal_w`), **Adjacent** (`p_adjacent_w` + `t_adjacent_c`), and nocturnal **Sky LWR** (`p_lwr_w`) rows when active so displayed components match the main Heat Gain / Heat Loss gauge.
- **Season-smart tiles (`Heating` vs `Cooling`)**:
  - Top metrics bar shows **Feels Like (`To`)** with PMV comfort category in Heating mode (keeping **Condensation** in Cooling mode).
  - Energy & Cost Intelligence shows cumulative **Heat Lost (kWh)** in Heating mode (keeping **Shading Savings** in Cooling mode).
  - In Heating mode, open curtains use a positive green color (`#00C896`) because solar gain helps heating.
- **Comfort, condensation/mold risk, and 2R2C/UKF metrics**:
  - Added **Window Glass** temperature row and a red alert banner when `condensation_mold_risk` is `on`.
  - Added **Wall Mass** (`t_mass_c`), **Inverter PLR/PLF**, **Coil ADP** (cooling), **UKF `Q_dist`**, and **Time Const (`τ`)** (`tau_hours` is now also exported on `empirical_k_factor` attributes so it displays even while EMHASS sensors remain disabled by default).
  - Header subtitle shows **Standby** instead of `COP 0.00` when the heat pump/AC is idle.
  - `To 1°C` shows `>10h` / `>10ч` when capped at 600 minutes.
  - Added Russian translation for the low-solar overcast/twilight curtain detection pause note.
- **24h Thermal Trend zoom (`ECharts`)**:
  - Added inside pinch/scroll zoom and a compact slider `dataZoom` with Y-axis auto-rescaling (`filterMode: 'filter'`), so quiet periods stay readable alongside short high-power HVAC spikes.
