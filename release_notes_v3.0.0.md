# Thermal Balance v3.0.0: 2R2C/UKF Digital Twin, ISO Physics, PRBC & EMHASS

A major pure-Python physics, identification, comfort, and ecosystem upgrade with zero external runtime dependencies (`requirements: []`).

## What's New in v3.0.0

### 1. 2R2C Digital Twin & 4-State UKF (`[T_air, T_mass, K, Q_dist]`)
* Added ISO 13790 internal thermal mass geometry (`a_mass`, `h_air_mass`, `tau_hours()`, `effective_solar_aperture()`).
* Implemented a compact pure-Python 4-state Unscented Kalman Filter (`ThermalUKF`) with Cholesky jitter fallback, `<= 10 s` ODE sub-stepping, and scalar measurement update (no matrix inversion).
* Separated process noise per Radecki & Hencey (2012): sudden unmodeled heat spikes (oven, guests) are absorbed into `Q_dist` and gate K-factor calibration (`disturbance_gating` when `|Q_dist| > 250 W`).
* Freezes `K` during open-window and defrost events and persists `T_mass`, `K`, and `Q_dist` via Home Assistant `.storage`.

### 2. Gated Trapezoidal Integral K-Factor Calibration
* Replaced noisy 10-minute point-wise `dT/dt` differentiation with a rolling **30 to 60 minute trapezoidal integral balance** using time-scaled effective capacity `C_eff = C_air + C_mass * clip(dt / 4h, 0.05, 1.0)`.
* Added automatic gating for open windows (contact sensor or VTherm-style drop detection `>= 0.05 °C/min`), 15-minute post-window settling, heat pump defrost zones, sharp solar transients (`|ΔP_solar| > 150 W`), low `|ΔT| < 1.5 K`, and UKF disturbances.
* Subtracts closed-window AIM-2 infiltration, nocturnal sky LWR cooling, and adjacent apartment heat transfer so they do not bias the learned external wall K-factor.

### 3. Solar, Glazing & Curtain Optical Physics
* Upgraded clear-sky irradiance to **Ineichen-Perez (2002)** with `hass.config.elevation`, Linke turbidity, day-of-year eccentricity, and low-sun stability clamps; documented direct compatibility with `ha-open-meteo-solar-forecast` W/m² sensors.
* Upgraded vertical-window diffuse sky transposition to **Perez (1990)** anisotropic 8-bin model.
* Added **Karlsson & Roos (2000)** angular SHGC with optional Step 1 `glazing_type` selector (`standard_double`, `low_e_single`, `low_e_triple`, `tinted`, `single_clear`).
* Upgraded curtains to **ISO 15099 / Kotey & Wright (2009)** splitting direct transmittance $\tau$ and secondary inward heat transfer $A_i \cdot N_i$, added `blackout_light`, and modeled wind cooling on `external` shutters.

### 4. Dynamic HVAC Psychrometrics & Apartment Heat Flows
* Replaced linear SHR with **ADP/BF dynamic SHR** (bisection on saturated enthalpy from `ac_airflow`), yielding `SHR = 1.0` on dry hot days and higher latent dehumidification on humid days.
* Upgraded heating COP to **Staffell et al. (2012)** with smooth inverter **PLR/PLF** modulation (peaking near 40% load) and enhanced defrost penalty in `-5..+5 °C, RH >= 75%`.
* Added altitude-corrected atmospheric pressure, air density, and volumetric heat capacity (ASHRAE Fundamentals).
* Added simplified **AIM-2** closed-window infiltration, **Larsen & Heiselberg (2008) / EN 16798-7** directional open-window ventilation, and nocturnal longwave sky cooling (`q_LWR`).
* Added optional Step 3 sensors: `sensor_internal_power` (auto-normalizing `W`/`kW`/`mW`) and `sensor_t_adjacent` (corridor/neighbor zone).
* Added automatic `weather.*` fallbacks for outdoor `humidity`, `wind_speed`, and `wind_bearing` (degrees and compass strings).

### 5. Comfort (ISO 7730), Moisture Safety (ISO 13788), PRBC, EMHASS & Assist/MCP
* Added `sensor.*_operative_temperature` (`T_o`, `MRT`, `T_mass`, window surface temp, radiant asymmetry, ISO 7730 Annex D Fanger PMV/PPD) and linked radiative overheating directly to `recommend_close_curtains`.
* Upgraded `recommend_open_window` to an **enthalpy + dew-point economizer** (blocking cooler but muggy outdoor air, with temperature fallback when RH sensors are absent).
* Added `binary_sensor.*_condensation_mold_risk` per EN ISO 13788 (`f_Rsi`, dew point, 80% critical surface RH; stays off when `sensor_rh_in` is absent).
* Added `binary_sensor.*_recommend_precool_preheat` (PRBC tariff advisor using 24h `electricity_rate` history, room $\tau$, and a **15-minute anti-short-cycle guard**).
* Added 4 disabled-by-default **EMHASS** diagnostic sensors: `thermal_resistance_r`, `thermal_capacity_c`, `thermal_time_constant_tau`, and `effective_solar_aperture`.
* Added read-only `thermal_balance.get_diagnostic_report` (`ServiceResponse`) for Home Assistant Assist / MCP tools and enriched `calculate_cooling_needs` with `tau_hours`, `prbc_mode`, and `recommended_setpoint_offset_c`.
* Updated `thermal-balance-card.js` with `Feels Like (To)` (`MRT`, `PMV`), radiative overheating curtain banner, and PRBC pre-cool/pre-heat banner.

## Verification
* `pytest -v`: **115 passed**.
* Validated `manifest.json` (`version: 3.0.0`, `requirements: []`), `strings.json == translations/en.json`, `translations/ru.json`, and `icons.json`.
* Verified `thermal-balance-card.js` syntax with `node --check`.
