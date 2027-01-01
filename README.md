# 🌡️ Thermal Balance — Home Assistant Custom Component & Premium Card

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/default)
[![version](https://img.shields.io/badge/version-v3.0.1-blue.svg)](https://github.com/meksspirt/thermal_balance/releases/latest)
[![Tests](https://github.com/meksspirt/thermal_balance/actions/workflows/test.yml/badge.svg)](https://github.com/meksspirt/thermal_balance/actions)
[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?repository=https%3A%2F%2Fgithub.com%2Fmeksspirt%2Fthermal_balance&category=Integration)

**Thermal Balance** is a pure-Python, zero-dependency (`requirements: []`) physics-based custom integration and Lovelace dashboard card for Home Assistant. It models room thermodynamics as a **2R2C digital twin** (`T_air` + `T_mass`) in both **cooling** (summer AC) and **heating** (winter heat pump) modes, combining a compact 4-state Unscented Kalman Filter (`[T_air, T_mass, K, Q_dist]`), gated trapezoidal integral $K$-factor calibration, Ineichen-Perez/Perez solar physics, Karlsson & Roos angular SHGC, ISO 15099 curtain optics, dynamic ADP/BF SHR, Staffell + inverter PLR COP curves, AIM-2 infiltration, Larsen & Heiselberg ventilation, nocturnal sky cooling, ISO 13788 condensation/mold risk, ISO 7730 thermal comfort (`T_o`, `MRT`, PMV/PPD), tariff PRBC pre-cooling/pre-heating, EMHASS parameter export, and a structured Assist/MCP diagnostic service.

---

## 🌟 Key Features

* **🧠 2R2C Digital Twin & 4-State UKF (`[T_air, T_mass, K, Q_dist]`)**:
  * Splits room thermal capacity into fast-responding air (`C_air`) and slow building mass (`C_mass`) on pure Python (zero `numpy`/`scipy` dependencies).
  * Absorbs sudden unmodeled heat spikes (oven, guests) into `Q_dist` per Radecki & Hencey (2012) and freezes `K` during open windows or defrost cycles.
  * Persists UKF state (`T_mass`, `K`, `Q_dist`) across Home Assistant restarts via `.storage`.
* **🧮 Gated Trapezoidal Integral $K$-Factor Calibration (30 to 60 min)**:
  * Replaces noisy 10-minute point-wise `dT/dt` differentiation with a rolling trapezoidal integral balance and time-scaled effective capacity `C_eff`, eliminating false wall inertia spikes.
  * Automatic sample gating pauses calibration on open windows (contact sensor or VTherm-style drop detection at `>= 0.05 °C/min`), 15-minute post-window settling, heat pump defrost zones, sharp solar transients, low `|ΔT|`, and UKF disturbances (`|Q_dist| > 250 W`).
  * Compensates closed-window AIM-2 infiltration, nocturnal sky radiative cooling, and adjacent apartment heat transfer so they do not bias external wall `K`.
* **☀️ Solar, Glazing & Curtain Optical Physics**:
  * **Ineichen-Perez (2002)** clear-sky irradiance adjusted for `hass.config.elevation` and cloud cover (`Kasten-Czeplak`), plus direct support for `ha-open-meteo-solar-forecast` W/m² sensors.
  * **Erbs (1982)** diffuse fraction decomposition and **Perez (1990)** anisotropic transposition for vertical facades.
  * **Karlsson & Roos (2000)** angular SHGC with selectable `glazing_type` (`standard_double`, `low_e_single`, `low_e_triple`, `tinted`, `single_clear`).
  * **ISO 15099 / Kotey & Wright (2009)** curtain optics separating direct transmittance $\tau$ and secondary inward heat transfer $A_i \cdot N_i$ (`external`, `blackout_light`, `roller_gaps`, `standard`, `blinds`, dark indoor `blackout`).
* **❄️🔥 Dynamic HVAC Psychrometrics & Inverter Curves**:
  * Full **Cooling** and **Heating** (Heat Pump / `Auto`) support with altitude-corrected atmospheric pressure and air density (ASHRAE Fundamentals).
  * Dynamic **SHR via Apparatus Dew Point / Bypass Factor (ADP/BF)** from `ac_airflow` (`SHR -> 1.0` on dry hot days).
  * **Staffell et al. (2012)** ASHP heating COP regression, smooth inverter **Part-Load Ratio (`PLR`/`PLF`)** modulation peaking near 40% load, and humid-freezing defrost penalty (`-5..+5 °C`, `RH >= 75%`).
* **🏠 Realistic Apartment Flows & Free `weather.*` Fallbacks**:
  * Simplified **AIM-2** closed-window background infiltration (stack + wind + exposure).
  * **Larsen & Heiselberg (2008) / EN 16798-7** directional single-sided open-window ventilation (windward, parallel, leeward).
  * **Nocturnal longwave sky cooling (`q_LWR`)** driven by dew point, cloud cover, and wind convection.
  * Optional dynamic appliances power sensor (`sensor_internal_power`, auto-normalizing `W`/`kW`/`mW`) and adjacent hallway/neighbor temperature (`sensor_t_adjacent`).
  * Automatically falls back to `weather.*` attributes (`humidity`, `wind_speed`, `wind_bearing`) when dedicated sensors are omitted.
* **🌡️ Thermal Comfort (ISO 7730 / ASHRAE 55) & Moisture Safety (ISO 13788)**:
  * `sensor.*_operative_temperature`: reports operative temperature `T_o`, mean radiant temperature `MRT`, heated window surface temperature, radiant asymmetry, and Fanger **PMV / PPD** (Annex D).
  * `binary_sensor.*_recommend_close_curtains`: reacts to both high solar load and radiative overheating from sun-heated glazing.
  * `binary_sensor.*_recommend_open_window`: **enthalpy + dew-point economizer** blocks humid outdoor air even when cooler by dry-bulb temperature (with temperature fallback when humidity is unavailable).
  * `binary_sensor.*_condensation_mold_risk`: real-time inner glazing surface temperature `T_si`, `f_Rsi`, and 80% critical mold humidity alert (disabled when `sensor_rh_in` is absent).
* **⏱️ Tariff PRBC, EMHASS Export & Assist / MCP Service**:
  * `binary_sensor.*_recommend_precool_preheat`: rule-based pre-cooling/pre-heating advisor driven by 24h `electricity_rate` history and room time constant $\tau = R \cdot C$, with a **15-minute anti-short-cycle guard**.
  * 4 disabled-by-default diagnostic sensors for **EMHASS**: `thermal_resistance_r` (K/W), `thermal_capacity_c` (Wh/K), `thermal_time_constant_tau` (h), `effective_solar_aperture` (m²).
  * Read-only `thermal_balance.get_diagnostic_report` (`ServiceResponse`) returns a structured JSON diagnosis (temperatures, comfort, heat balance drivers, recommendations, EMHASS parameters) for Home Assistant Assist and MCP tools.
* **🎛️ Interactive Controls & Official Services**:
  * `select.thermal_balance_hvac_mode` (`cooling`, `heating`, `auto`), `select.thermal_balance_curtain_type` (including `blackout_light`), `button.thermal_balance_reset_daily`, `button.thermal_balance_reset_k_factor`, `number.thermal_balance_electricity_rate`.
  * Services: `reset_accumulators`, `recalibrate_k_factor`, `calculate_cooling_needs` (now includes `tau_hours`, `prbc_mode`, `recommended_setpoint_offset_c`), and `get_diagnostic_report`.
* **🧙‍♂️ 3-Step Wizard Config Flow & Gold Quality Reconfiguration**:
  * Clean 3-step setup: **Step 1:** Room Geometry & Glazing $\rightarrow$ **Step 2:** Equipment & Shading $\rightarrow$ **Step 3:** Sensors & Weather.
  * Full `async_step_reconfigure` and validated `OptionsFlow`.
* **📱 Lovelace Dashboard Card (`custom:thermal-balance-card`)**:
  * Displays `Feels Like (To)` with `MRT` and `PMV`, radiative overheating curtain alert, and PRBC pre-cool/pre-heat tariff banner.
  * Automatic RU/EN localization via `hass.locale.language`, compact mobile mode (`compact: true`), cooling/heating themes, and interactive 24h ECharts trend graph.

---

## 📖 Complete Documentation & Guide

For detailed physics equations, configuration walkthrough, full entity tables, card styling, and FAQ, read our [📖 GUIDE.md Documentation](GUIDE.md).

---

## 📁 Repository Structure

```
custom_components/thermal_balance/
├── __init__.py                # Integration setup, services & Lovelace resource registration
├── config_flow.py             # 3-step Wizard Config, Options & Reconfigure Flow
├── const.py                   # Constants, default coefficients & entity IDs
├── coordinator.py             # Thin Home Assistant event glue coordinator
├── engine.py                  # Pure domain calculations, calibrator & advisors
├── model.py                   # Pure thermodynamic & solar physics engine
├── sensor.py                  # Analytical sensors & accumulators
├── binary_sensor.py           # Smart recommendation & capacity binary sensors
├── button.py                  # Daily accumulator & K-factor reset buttons
├── number.py                  # Dynamic electricity tariff entity
├── select.py                  # HVAC mode & curtain type select entities
├── diagnostics.py             # Home Assistant Diagnostics dump support
├── quality_scale.yaml         # Home Assistant Quality Scale compliance rules
├── services.yaml              # Official Home Assistant action descriptions
├── icons.json                 # Quality scale MDI icon localization
├── thermal-balance-card.js    # Premium Lovelace card (i18n, compact view, themes)
├── echarts.min.js             # Built-in ECharts graphing engine
├── manifest.json              # Integration manifest
├── hacs.json                  # HACS repository configuration
├── strings.json               # Localized UI schema strings
└── translations/
    ├── en.json                # English UI translations
    └── ru.json                # Russian UI translations
.github/workflows/
└── test.yml                   # CI/CD automated test & HACS validation suite
tests/
├── mock_ha.py                 # Standalone Home Assistant test harness
├── test_model.py              # Physics & clear-sky thermodynamic unit tests
├── test_engine.py             # Pure domain engine, tracker, calibrator tests
├── test_coordinator.py        # Coordinator, sunrise/sunset & action tests
├── test_config_flow.py        # 3-step Config/Options/Reconfigure flow tests
├── test_diagnostics.py        # Diagnostic dump tests
└── test_services.py           # Services & ServiceValidationError tests
```

---

## 🚀 Installation

### Option 1: HACS (Recommended)

1. Open **HACS** $\rightarrow$ **Integrations** $\rightarrow$ **3 dots (top right)** $\rightarrow$ **Custom Repositories**.
2. Add Repository URL: `https://github.com/meksspirt/thermal_balance`
3. Category: **Integration**.
4. Click **Install**.
5. Restart Home Assistant.

### Option 2: Manual Installation

1. Copy the `custom_components/thermal_balance` directory into your Home Assistant `<config>/custom_components/` folder.
2. Restart Home Assistant.

---

## ⚙️ Setup & Configuration

1. In Home Assistant, navigate to **Settings** $\rightarrow$ **Devices & Services** $\rightarrow$ **Add Integration**.
2. Search for **Thermal Balance**.
3. Follow the 3-step setup wizard:
   * **Step 1: Room Geometry & Architecture** (Floor area $m^2$, ceiling height $m$, glazing area $m^2$, wall & window $U$-values, glazing type for angular SHGC, baseline internal gain).
   * **Step 2: Equipment & Shading** (Rated AC power $W$, airflow volume $m^3/h$, ISO 15099 curtain type including `blackout_light`, electricity tariff).
   * **Step 3: Sensors & Meteorological Inputs** (Required: Indoor Temp, Outdoor Temp, AC Power. Optional: Solar W/m² or Open-Meteo Solar Forecast sensor, Weather with automatic RH/wind fallbacks, Climate, Window contact, Lux sensor, Humidity, Appliances Power W/kW, Adjacent Room/Corridor Temp).
4. Click **Submit**.

---

## 🎨 Lovelace Dashboard Card

Add the custom card to your dashboard:

```yaml
type: custom:thermal-balance-card
compact: true               # Set true for mobile dashboards
title: "Bedroom Climate"    # Optional custom title
```

---

## 📄 License

MIT License © [meksspirt](https://github.com/meksspirt)
