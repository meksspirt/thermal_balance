# 🚀 Thermal Balance v2.3.0 — Realistic COP, Heating Balance, Passive K-Factor Calibration & Recorder Optimization

A major thermodynamic accuracy, heating-mode reliability, and Recorder optimization release informed by real-world Home Assistant telemetry.

---

## 🌟 What's New in v2.3.0

### 🌡️ 1. Realistic Heat Pump / AC COP & Psychrometrics
* **Heat-Exchanger Coil Pinch & Parasitic Overhead**:
  * Added condenser/evaporator pinch temperature lift (`+20 K` total lift) and subtracted indoor fan/standby electronics overhead (`25 W`) before applying compressor Carnot scaling.
  * Eliminated unrealistic clamping at `COP = 5.5` during winter heating and `5.0` during summer cooling; removed the symmetric `abs()` bug in cooling mode so cooler outdoor temperatures yield higher COP.
* **Frost / Defrost Penalty**:
  * Modeled heat-pump COP degradation in humid freezing weather (`-5°C .. +5°C` and `RH_out >= 75%`).
* **Measured Louver Exit Temperature (`sensor_t_ac_exit`) Psychrometrics**:
  * Heating mode now conserves humidity ratio (`W_exit = W_in`) instead of falsely creating moisture at discharge temperature.
  * Cooling mode caps discharge humidity at near-saturation (`min(W_in, W_sat(T_exit, 95%))`).

### 🔥 2. Heating-Mode Energy Accumulators & Signed Balances
* **New `Heat Lost` Sensor (`sensor.*_total_heat_lost`)**:
  * Tracks cumulative heat losses (`kWh`) monotonically with `SensorStateClass.TOTAL_INCREASING`.
  * Updated `Heat Absorbed` (`sensor.*_total_heat_absorbed`) to `SensorStateClass.TOTAL_INCREASING`.
* **Signed Daily & Total Thermal Balances**:
  * Fixed `daily_thermal_balance` and `net_thermal_balance` signs in heating mode: `(E_absorbed - E_lost) + E_heating - E_cooling`.
  * Removed invalid `SensorStateClass.TOTAL` on signed balance sensors (`state_class=None`) while retaining `UnitOfEnergy.KILO_WATT_HOUR`.
* **Trapezoidal Integration**:
  * Replaced rectangular Riemann steps with bounded trapezoidal averaging across consecutive readings.
* **Neutral Sensor Naming**:
  * Renamed `ac_heat_output` to **HVAC Thermal Output** / **Тепловая мощность HVAC**.

### 🏠 3. Empirical K-Factor Calibration & Internal Heat Gains
* **Baseline Internal Heat Gain (`internal_heat_gain`)**:
  * Added configurable constant indoor heat gain (occupants, electronics, adjacent heated rooms) in Config Flow, Options Flow, Reconfigure Flow, and Diagnostics (`0 W` default).
  * Included in `p_env`, `t_equilibrium`, `required_ac_power`, and dynamic K-factor estimation.
* **Passive Decay Calibration & Cooldown**:
  * `InsulationCalibrator` now learns HLC both during active HVAC operation (`>= 50 W`) and during calm passive thermal decay (`< 20 W`, `|ΔT| >= 3 K`), with a 15-minute post-window-close settling guard (`window_settling`).
* **Clean Startup & `samples_count` Persistence**:
  * Deferred initial recalculation until `EVENT_HOMEASSISTANT_STARTED` when HA is booting and blocked `recalculate()` while mandatory sensors are unavailable, preventing `-10.0°C/h` boot spikes.
  * Restored `samples_count` and active empirical `hlc_closed` across restarts.

### 🪟 4. Shading Savings, Solar, Ventilation & Card Fixes
* **Monotonic Shading Savings (`shading_daily_savings`)**:
  * Integrated electrical shading savings step-by-step (`daily_shading_saved_elec_kwh`) so nighttime COP changes do not make daily savings fluctuate up and down.
  * Disabled shading savings accrual in `heating` mode (`is_heating=True`) and fixed `p_solar_incident` for `external` shutters (`g=0.0`).
  * Paused automatic illuminance-based curtain detection during overcast winter twilight (`solar_irradiance < 80 W/m²`) and scaled threshold dynamically with outdoor irradiance.
* **Solar & Ventilation Physics**:
  * Replaced naive diffuse fraction `kd` with Erbs (1982) clearness-index + weather `cloud_coverage` weighting.
  * Added thermal stack effect (`0.45 * sqrt(|ΔT|)`), isotropic wind fallback when `sensor_wind_direction` is omitted, `15 ACH` cap, and `mph` / `kn` / `ft/s` wind speed conversion.
* **Comfort Target, Advice & Config Flow**:
  * `required_ac_power` now reads target setpoint from `sensor_climate` (`temperature` / `target_temp_low` / `target_temp_high`) when available.
  * Fixed `binary_sensor.*_open_window_recommended` `advice` text when heating mode or comfortable indoor temperature prevents opening windows.
  * `ReconfigureFlow` now clears stale `entry.options` (`options={}`), and `OptionsFlow` validates sensor existence.
* **Lovelace Card (`thermal-balance-card.js`)**:
  * Fixed `SENSOR_MAP` auto-discovery suffixes for `_open_window_recommended`, `_close_curtains_recommended`, `_hvac_thermal_output`, and `_time_to_1degc`.
  * Removed duplicate `www/thermal_balance/thermal-balance-card.js`.

### ⚡ 5. Recorder Optimization & Unified `Store` Persistence
* **~80–95% Fewer Recorder Writes**:
  * Rounded instantaneous powers to `1 W` and `time_to_1deg` to whole minutes (capped at `600 min`).
  * Added coordinator publish deadband (`>= 1 W`, `>= 0.005 kWh`, `>= 0.01` currency, `>= 0.05` COP/K/°C, `>= max(1 min, 2%)` time) so `0.01°C` sensor jitter does not flood SQLite.
  * Moved volatile attributes (`dt_dt_c_per_h`, `p_storage_w`, `p_wall_dynamic_w`) out of `empirical_k_factor` into `diagnostics.py` and a new disabled-by-default diagnostic sensor `temp_change_rate`.
* **Home Assistant `Store` Persistence**:
  * Added unified `.storage` persistence (`Store`) saved on stop, resets, and every 5 minutes (with `RestoreEntity` fallback for seamless migration).

---

## 🧪 Testing & Verification
* **90 unit tests** passing in `tests/` (`pytest -v`).
* Validated JSON schemas in `manifest.json`, `strings.json`, `icons.json`, and `translations/`.
