"""Pure domain thermal balance calculations, time-series history, calibration, and energy tracking."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from .const import (
    BINARY_SENSOR_CONDENSATION_MOLD_RISK,
    BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY,
    BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS,
    BINARY_SENSOR_RECOMMEND_OPEN_WINDOW,
    BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT,
    DEFAULT_GLAZING_TYPE,
    HVAC_MODE_AUTO,
    HVAC_MODE_COOLING,
    HVAC_MODE_HEATING,
    SENSOR_AC_CARNOT_COP,
    SENSOR_AC_CONDENSATION_RATE,
    SENSOR_AC_ENERGY_COST,
    SENSOR_AC_HEAT_OUTPUT,
    SENSOR_AC_THERMAL_ENERGY_TOTAL,
    SENSOR_DAILY_THERMAL_BALANCE,
    SENSOR_EFFECTIVE_SOLAR_APERTURE,
    SENSOR_EMPIRICAL_K_FACTOR,
    SENSOR_EQUILIBRIUM_TEMPERATURE,
    SENSOR_INSTANT_HEAT_GAIN,
    SENSOR_INSTANT_NET_BALANCE,
    SENSOR_NET_THERMAL_BALANCE,
    SENSOR_OPERATIVE_TEMPERATURE,
    SENSOR_REQUIRED_AC_POWER,
    SENSOR_SHADING_DAILY_SAVINGS,
    SENSOR_TEMP_CHANGE_RATE,
    SENSOR_THERMAL_CAPACITY_C,
    SENSOR_THERMAL_RESISTANCE_R,
    SENSOR_THERMAL_TIME_CONSTANT_TAU,
    SENSOR_TIME_TO_1DEG,
    SENSOR_TOTAL_HEAT_ABSORBED,
    SENSOR_TOTAL_HEAT_LOST,
)
from .model import (
    GLAZING_SPECS,
    RoomGeometry,
    ThermalCalculationResult,
    ThermalUKF,
    ThermodynamicInputs,
    calculate_ac_performance,
    calculate_air_volumetric_heat_capacity_wh_m3k,
    calculate_closed_infiltration_ach,
    calculate_curtain_optical_factors,
    calculate_dynamic_k_factor,
    calculate_integral_k_factor,
    calculate_sky_lwr_cooling,
    calculate_solar_radiation,
    calculate_thermal_balance,
    evaluate_prbc_precool_preheat,
)

_LOGGER = logging.getLogger(__name__)


def parse_cloud_coverage(
    weather_state: str | None,
    weather_attributes: dict[str, Any] | None = None,
) -> float:
    """Parse cloud coverage percentage from weather entity state and attributes."""
    if weather_attributes and "cloud_coverage" in weather_attributes:
        try:
            return float(weather_attributes["cloud_coverage"])
        except (ValueError, TypeError):
            pass

    if not weather_state or weather_state in ("unknown", "unavailable"):
        return 0.0

    cond = weather_state.lower().strip()
    if cond in ("sunny", "clear-night", "clear"):
        return 0.0
    if cond in ("partlycloudy", "windy", "windy-variant"):
        return 40.0
    if cond in ("cloudy", "fog"):
        return 80.0
    if cond in ("rainy", "pouring", "lightning", "lightning-rainy", "snowy", "snowy-rainy", "hail"):
        return 95.0

    return 0.0


_COMPASS_BEARINGS: dict[str, float] = {
    "N": 0.0,
    "NNE": 22.5,
    "NE": 45.0,
    "ENE": 67.5,
    "E": 90.0,
    "ESE": 112.5,
    "SE": 135.0,
    "SSE": 157.5,
    "S": 180.0,
    "SSW": 202.5,
    "SW": 225.0,
    "WSW": 247.5,
    "W": 270.0,
    "WNW": 292.5,
    "NW": 315.0,
    "NNW": 337.5,
}


def parse_wind_bearing(raw_bearing: Any) -> float | None:
    """Parse wind bearing from degrees (numeric/string) or 16-point compass string."""
    if raw_bearing is None:
        return None
    if isinstance(raw_bearing, bool):
        return None
    if isinstance(raw_bearing, (int, float)):
        if math.isnan(raw_bearing) or math.isinf(raw_bearing):
            return None
        return float(raw_bearing) % 360.0
    text = str(raw_bearing).strip().upper()
    if not text or text in ("UNKNOWN", "UNAVAILABLE", "NONE"):
        return None
    if text in _COMPASS_BEARINGS:
        return _COMPASS_BEARINGS[text]
    try:
        val = float(text)
    except ValueError:
        return None
    if math.isnan(val) or math.isinf(val):
        return None
    return val % 360.0


def normalize_power_watts(raw_power: float, unit_of_measurement: str | None) -> float:
    """Normalize electrical power reading to Watts (W)."""
    unit = (unit_of_measurement or "").lower().strip()
    if unit == "kw":
        val = raw_power * 1000.0
    elif unit == "mw":
        val = raw_power / 1000.0
    else:
        val = raw_power
    return max(0.0, val)


def normalize_wind_speed(raw_speed: float, unit_of_measurement: str | None) -> float:
    """Normalize wind speed to meters per second (m/s)."""
    unit = (unit_of_measurement or "").lower().strip()
    if unit in ("km/h", "kmh"):
        val = raw_speed / 3.6
    elif unit == "mph":
        val = raw_speed * 0.44704
    elif unit in ("kn", "kt", "kts", "knots"):
        val = raw_speed * 0.514444
    elif unit == "ft/s":
        val = raw_speed * 0.3048
    else:
        val = raw_speed
    return max(0.0, val)


def resolve_is_heating(
    hvac_mode: str,
    climate_state: str | None,
    climate_action: str | None,
    t_out: float,
    t_in: float,
) -> bool:
    """Determine whether HVAC system is in heating or cooling mode."""
    if hvac_mode == HVAC_MODE_HEATING:
        return True
    if hvac_mode == HVAC_MODE_COOLING:
        return False

    # HVAC_MODE_AUTO
    if climate_action:
        action = climate_action.lower().strip()
        if action in ("heating", "heat"):
            return True
        if action in ("cooling", "cool"):
            return False

    if climate_state and climate_state not in ("unknown", "unavailable"):
        state = climate_state.lower().strip()
        if state in ("heat", "heating"):
            return True
        if state in ("cool", "cooling"):
            return False

    return bool(t_out < 16.0 and t_out < t_in)


def resolve_curtains_closed(
    illuminance_lux: float,
    illuminance_threshold: float,
    has_illuminance_sensor: bool,
    is_daylight: bool,
    solar_irradiance: float | None = None,
) -> tuple[bool, str | None]:
    """Determine curtain closure state and explanation note based on daylight and illuminance."""
    if not has_illuminance_sensor:
        return False, "Illuminance sensor not configured"

    if not is_daylight:
        return False, "Night: auto curtain detection disabled (lux threshold not applied)"

    if solar_irradiance is not None:
        if solar_irradiance < 80.0:
            return False, "Low outdoor solar irradiance (overcast/twilight): auto curtain detection paused"
        effective_threshold = min(illuminance_threshold, solar_irradiance * 1.5 * 0.45)
        is_closed = illuminance_lux < effective_threshold
        return is_closed, None

    is_closed = illuminance_lux < illuminance_threshold
    return is_closed, None


class ThermalHistoryTracker:
    """Tracks indoor temperature history and calculates dT/dt derivative using rolling linear regression."""

    def __init__(self, maxlen: int = 60, window_minutes: int = 10) -> None:
        """Initialize the history tracker."""
        self._history: deque[tuple[datetime, float]] = deque(maxlen=maxlen)
        self.window_minutes = window_minutes

    @property
    def history(self) -> deque[tuple[datetime, float]]:
        """Return the temperature history buffer."""
        return self._history

    @property
    def span_seconds(self) -> float:
        """Return time span covered by buffered temperature readings in seconds."""
        if len(self._history) < 2:
            return 0.0
        return (self._history[-1][0] - self._history[0][0]).total_seconds()

    def reset(self) -> None:
        """Clear all historical readings."""
        self._history.clear()

    def recent_drop_rate_c_per_min(self, now: datetime, lookback_minutes: float = 5.0) -> float:
        """Return positive cooling drop rate (°C/min) over the recent lookback window."""
        if len(self._history) < 2:
            return 0.0
        cutoff = now - timedelta(minutes=lookback_minutes)
        recent = [(t, temp) for t, temp in self._history if t >= cutoff]
        if len(recent) < 2:
            return 0.0
        elapsed_sec = (recent[-1][0] - recent[0][0]).total_seconds()
        if elapsed_sec < 60.0:
            return 0.0
        drop_c = recent[0][1] - recent[-1][1]
        if drop_c <= 0.0:
            return 0.0
        return drop_c / (elapsed_sec / 60.0)

    def update(self, now: datetime, t_in: float) -> float:
        """Append indoor temperature reading and return rate of change dT/dt in °C/hour."""
        if not self._history:
            self._history.append((now, t_in))
        else:
            last_t, last_temp = self._history[-1]
            elapsed_sec = (now - last_t).total_seconds()
            temp_delta = abs(t_in - last_temp)

            if elapsed_sec >= 20.0 or temp_delta >= 0.02:
                if elapsed_sec < 5.0:
                    self._history[-1] = (now, t_in)
                else:
                    self._history.append((now, t_in))

        # Filter out readings older than the time window
        cutoff = now - timedelta(minutes=self.window_minutes)
        while self._history and self._history[0][0] < cutoff:
            self._history.popleft()

        # Need at least 3 points spanning at least 45 seconds for meaningful slope
        if len(self._history) < 3:
            return 0.0

        t0 = self._history[0][0]
        t_span = (self._history[-1][0] - t0).total_seconds()
        if t_span < 45.0:
            return 0.0

        # Linear regression slope in °C per hour
        times_h = [(t - t0).total_seconds() / 3600.0 for t, _ in self._history]
        temps = [temp for _, temp in self._history]

        n = len(times_h)
        mean_t = sum(times_h) / n
        mean_temp = sum(temps) / n

        denom = sum((t - mean_t) ** 2 for t in times_h)
        if denom <= 1e-7:
            return 0.0

        numer = sum((times_h[i] - mean_t) * (temps[i] - mean_temp) for i in range(n))
        slope = numer / denom

        # Clamp slope to realistic building thermodynamic bounds (-10°C/h to +10°C/h)
        return max(-10.0, min(10.0, slope))


@dataclass
class _IntegralSample:
    """Single clean snapshot stored in the trapezoidal integral K-calibration buffer."""

    timestamp: datetime
    t_in: float
    delta_t_env: float
    p_solar: float
    p_internal: float
    p_hvac_signed: float


class InsulationCalibrator:
    """Trapezoidal integral-balance EMA estimator for building Heat Loss Coefficient (empirical K-factor)."""

    def __init__(
        self,
        initial_hlc: float,
        min_window_sec: float = 1800.0,
        max_window_sec: float = 3600.0,
    ) -> None:
        """Initialize the calibrator."""
        self.empirical_k_val: float = initial_hlc
        self.samples_count: int = 0
        self.hlc_closed: float = initial_hlc
        self.last_calibration_time: datetime | None = None
        self.last_window_open_time: datetime | None = None
        self.calibration_mode: str = "idle"
        self.p_storage_w: float = 0.0
        self.p_wall_dynamic_w: float = 0.0
        self.min_window_sec: float = min_window_sec
        self.max_window_sec: float = max_window_sec
        self._integral_buffer: deque[_IntegralSample] = deque(maxlen=240)
        self._prev_p_solar: float | None = None
        self._prev_ac_power: float | None = None
        self._prev_ac_power_time: datetime | None = None
        self.auto_window_detected: bool = False
        self.integral_window_min: float = 0.0

    def reset(self, initial_hlc: float) -> None:
        """Reset calibration state."""
        self.empirical_k_val = initial_hlc
        self.samples_count = 0
        self.hlc_closed = initial_hlc
        self.last_calibration_time = None
        self.last_window_open_time = None
        self.calibration_mode = "idle"
        self.p_storage_w = 0.0
        self.p_wall_dynamic_w = 0.0
        self._integral_buffer.clear()
        self._prev_p_solar = None
        self._prev_ac_power = None
        self._prev_ac_power_time = None
        self.auto_window_detected = False
        self.integral_window_min = 0.0

    def _clear_buffer(self) -> None:
        """Clear integral accumulation buffer."""
        self._integral_buffer.clear()
        self.integral_window_min = 0.0

    def _is_defrost_gated(self, now: datetime, inputs: ThermodynamicInputs) -> bool:
        """Detect likely heat pump frost/defrost cycles to pause K-factor calibration."""
        if not (inputs.is_heating and inputs.ac_power >= 50.0):
            return False
        if not (-5.0 <= inputs.t_out <= 5.0 and inputs.rh_out >= 75.0):
            return False
        if inputs.has_t_ac_exit and inputs.t_ac_exit is not None and inputs.t_ac_exit < inputs.t_in + 2.0:
            return True
        if -3.0 <= inputs.t_out <= 3.0 and inputs.rh_out >= 85.0 and not inputs.has_t_ac_exit:
            return True
        if (
            self._prev_ac_power is not None
            and self._prev_ac_power_time is not None
            and self._prev_ac_power >= 150.0
        ):
            elapsed_s = (now - self._prev_ac_power_time).total_seconds()
            if 0.0 < elapsed_s <= 120.0 and inputs.ac_power < self._prev_ac_power * 0.60:
                return True
        return False

    def calibrate(
        self,
        now: datetime,
        geometry: RoomGeometry,
        inputs: ThermodynamicInputs,
        dt_dt_c_per_h: float,
        ac_max_cooling: float,
        ac_airflow: float,
        use_empirical_hlc: bool,
        history_span_sec: float = 0.0,
        recent_drop_rate_c_per_min: float = 0.0,
        has_window_sensor: bool = True,
        ukf_disturbance_w: float = 0.0,
    ) -> float:
        """Run gated trapezoidal integral K-factor estimation and return active HLC."""
        c_eff_short = geometry.c_air + 0.15 * geometry.c_mass

        # Compute current solar gain entering room (ISO 15099 + Karlsson & Roos)
        glazing_spec = GLAZING_SPECS.get(inputs.glazing_type, GLAZING_SPECS["standard_double"])
        wind_for_curtain = inputs.wind_speed_ms if inputs.has_wind_speed else 0.0
        curtain_g, *_ = calculate_curtain_optical_factors(
            curtain_type=inputs.curtain_type,
            curtains_closed=inputs.curtains_closed,
            g0_window=glazing_spec.g0,
            wind_speed_ms=wind_for_curtain,
        )
        p_sol, *_ = calculate_solar_radiation(
            window_area=geometry.window_area,
            solar_irradiance=max(0.0, inputs.solar_irradiance),
            curtain_g_factor=curtain_g,
            window_azimuth=inputs.window_azimuth,
            sun_elevation_deg=inputs.sun_elevation_deg,
            sun_azimuth_deg=inputs.sun_azimuth_deg,
            has_sun_position=inputs.has_sun_position,
            cloud_coverage_pct=inputs.cloud_coverage_pct,
            glazing_type=inputs.glazing_type,
            apply_angular_shgc=True,
        )

        # Gate 1: Physical open window contact sensor
        if inputs.window_is_open:
            self._clear_buffer()
            self.last_window_open_time = now
            self.auto_window_detected = False
            self.calibration_mode = "window_open"
            self.p_storage_w = c_eff_short * dt_dt_c_per_h
            self.p_wall_dynamic_w = 0.0
        # Gate 2: Auto-detected open window without contact sensor (VTherm 0.05 °C/min rule)
        elif (
            not has_window_sensor
            and inputs.t_out < inputs.t_in - 2.0
            and recent_drop_rate_c_per_min >= 0.05
            and (inputs.is_heating or inputs.ac_power < 20.0)
        ):
            self._clear_buffer()
            self.last_window_open_time = now
            self.auto_window_detected = True
            self.calibration_mode = "auto_window_open"
            self.p_storage_w = c_eff_short * dt_dt_c_per_h
            self.p_wall_dynamic_w = 0.0
        # Gate 3: 15-minute post-window thermal settling cooldown
        elif (
            self.last_window_open_time is not None
            and (now - self.last_window_open_time).total_seconds() < 900.0
        ):
            self._clear_buffer()
            self.calibration_mode = "window_settling"
            self.p_storage_w = c_eff_short * dt_dt_c_per_h
            self.p_wall_dynamic_w = 0.0
        else:
            self.auto_window_detected = False
            # Gate 4: Heat pump frost/defrost cycle gating
            if self._is_defrost_gated(now, inputs):
                self._clear_buffer()
                self.calibration_mode = "defrost_gating"
                self.p_storage_w = c_eff_short * dt_dt_c_per_h
                self.p_wall_dynamic_w = 0.0
            # Gate 5: Sharp solar transient gating
            elif (
                (self._prev_p_solar is not None and abs(p_sol - self._prev_p_solar) > 150.0)
                or (p_sol > 400.0 and abs(inputs.t_out - inputs.t_in) < 4.0)
            ):
                self._clear_buffer()
                self.calibration_mode = "solar_transient"
                self.p_storage_w = c_eff_short * dt_dt_c_per_h
                self.p_wall_dynamic_w = 0.0
            # Gate 5b: UKF unmodeled disturbance rejection (Radecki & Hencey)
            elif abs(ukf_disturbance_w) > 250.0:
                self._clear_buffer()
                self.calibration_mode = "disturbance_gating"
                self.p_storage_w = c_eff_short * dt_dt_c_per_h
                self.p_wall_dynamic_w = 0.0
            else:
                # Gate 6: Low delta-T or ineligible HVAC/passive transition band
                is_active_hvac = inputs.ac_power >= 50.0
                is_passive_drift = inputs.ac_power < 20.0 and abs(inputs.t_out - inputs.t_in) >= 2.0
                if not (is_active_hvac or is_passive_drift) or abs(inputs.t_out - inputs.t_in) < 1.5:
                    self._clear_buffer()
                    self.calibration_mode = "skipped"
                    self.p_storage_w = c_eff_short * dt_dt_c_per_h
                    self.p_wall_dynamic_w = 0.0
                else:
                    if is_active_hvac:
                        ac_perf_pre = calculate_ac_performance(inputs, ac_max_cooling, ac_airflow)
                        p_hvac = ac_perf_pre.p_heating if inputs.is_heating else ac_perf_pre.p_cooling_sensible
                        p_hvac_signed = p_hvac if inputs.is_heating else -p_hvac
                    else:
                        p_hvac_signed = 0.0

                    delta_t_env = inputs.t_out - inputs.t_in
                    c_vol = calculate_air_volumetric_heat_capacity_wh_m3k(
                        inputs.t_in, inputs.rh_in, inputs.elevation_m
                    )
                    inf_ach = calculate_closed_infiltration_ach(
                        delta_t_abs=abs(delta_t_env),
                        wind_speed_ms=inputs.wind_speed_ms,
                        has_wind_speed=inputs.has_wind_speed,
                        ceiling_height=geometry.ceiling_height,
                        external_walls_fraction=geometry.external_walls_fraction,
                    )
                    p_inf = inf_ach * geometry.volume * c_vol * delta_t_env
                    p_adj = (
                        geometry.hlc_adjacent * (inputs.t_adjacent - inputs.t_in)
                        if (inputs.has_t_adjacent and inputs.t_adjacent is not None)
                        else 0.0
                    )
                    if inputs.solar_irradiance < 20.0 and inputs.cloud_coverage_pct is not None:
                        p_lwr, _, _ = calculate_sky_lwr_cooling(
                            hlc_closed=self.empirical_k_val,
                            t_out=inputs.t_out,
                            rh_out=inputs.rh_out,
                            cloud_coverage_pct=inputs.cloud_coverage_pct,
                            wind_speed_ms=wind_for_curtain,
                        )
                    else:
                        p_lwr = 0.0
                    p_int_sensor = (
                        max(0.0, inputs.internal_power_sensor_w)
                        if inputs.has_internal_power_sensor
                        else 0.0
                    )
                    p_non_wall = max(0.0, inputs.internal_heat_gain) + p_int_sensor + p_inf + p_adj + p_lwr

                    sample = _IntegralSample(
                        timestamp=now,
                        t_in=inputs.t_in,
                        delta_t_env=delta_t_env,
                        p_solar=p_sol,
                        p_internal=p_non_wall,
                        p_hvac_signed=p_hvac_signed,
                    )

                    # Drop stale buffer across downtime gaps (> 5 min)
                    if self._integral_buffer:
                        elapsed_last = (now - self._integral_buffer[-1].timestamp).total_seconds()
                        if elapsed_last > 300.0:
                            self._integral_buffer.clear()
                        elif elapsed_last < 5.0:
                            self._integral_buffer[-1] = sample
                        elif elapsed_last >= 15.0:
                            self._integral_buffer.append(sample)
                    else:
                        self._integral_buffer.append(sample)

                    # Trim samples older than rolling max_window_sec
                    cutoff = now - timedelta(seconds=self.max_window_sec)
                    while self._integral_buffer and self._integral_buffer[0].timestamp < cutoff:
                        self._integral_buffer.popleft()

                    buf = self._integral_buffer
                    span_sec = (
                        (buf[-1].timestamp - buf[0].timestamp).total_seconds()
                        if len(buf) >= 2
                        else 0.0
                    )
                    self.integral_window_min = span_sec / 60.0

                    if len(buf) < 2 or span_sec < self.min_window_sec:
                        self.calibration_mode = "accumulating"
                        self.p_storage_w = c_eff_short * dt_dt_c_per_h
                        self.p_wall_dynamic_w = 0.0
                    else:
                        int_dt_env = 0.0
                        int_p_sol = 0.0
                        int_p_int = 0.0
                        int_p_hvac_signed = 0.0
                        for i in range(1, len(buf)):
                            s0 = buf[i - 1]
                            s1 = buf[i]
                            dt_h = (s1.timestamp - s0.timestamp).total_seconds() / 3600.0
                            if dt_h <= 0.0:
                                continue
                            int_dt_env += 0.5 * (s0.delta_t_env + s1.delta_t_env) * dt_h
                            int_p_sol += 0.5 * (s0.p_solar + s1.p_solar) * dt_h
                            int_p_int += 0.5 * (s0.p_internal + s1.p_internal) * dt_h
                            int_p_hvac_signed += 0.5 * (s0.p_hvac_signed + s1.p_hvac_signed) * dt_h

                        dt_hours = span_sec / 3600.0
                        delta_t_in_k = buf[-1].t_in - buf[0].t_in
                        k_win, p_storage, p_wall_dyn = calculate_integral_k_factor(
                            delta_t_in_k=delta_t_in_k,
                            int_delta_t_env_kh=int_dt_env,
                            int_p_solar_wh=int_p_sol,
                            int_p_internal_wh=int_p_int,
                            int_p_hvac_signed_wh=int_p_hvac_signed,
                            dt_hours=dt_hours,
                            c_air=geometry.c_air,
                            c_mass=geometry.c_mass,
                            hlc_theoretical=geometry.hlc_theoretical,
                        )
                        self.p_storage_w = p_storage
                        self.p_wall_dynamic_w = p_wall_dyn
                        self.calibration_mode = "integral_active" if is_active_hvac else "integral_passive"

                        if k_win is not None:
                            delta_cal_sec = (
                                (now - self.last_calibration_time).total_seconds()
                                if self.last_calibration_time
                                else 30.0
                            )
                            if delta_cal_sec >= 15.0:
                                tau = 300.0 if self.samples_count < 30 else 900.0
                                alpha = 1.0 - math.exp(-min(delta_cal_sec, 300.0) / tau)
                                self.empirical_k_val = (1.0 - alpha) * self.empirical_k_val + alpha * k_win
                                self.samples_count += 1
                                self.last_calibration_time = now

        # Always record previous solar/power for next-cycle transient & defrost checks
        self._prev_p_solar = p_sol
        self._prev_ac_power = inputs.ac_power
        self._prev_ac_power_time = now

        self.empirical_k_val = max(
            0.5 * geometry.hlc_theoretical,
            min(2.0 * geometry.hlc_theoretical, self.empirical_k_val),
        )

        if use_empirical_hlc and self.samples_count >= 5:
            self.hlc_closed = self.empirical_k_val
        else:
            self.hlc_closed = geometry.hlc_theoretical

        return self.hlc_closed

    def get_grade(self, hlc_theoretical: float) -> tuple[str, float]:
        """Return human-readable insulation grade and deviation percentage."""
        dev_pct = (
            (self.empirical_k_val - hlc_theoretical)
            / max(0.1, hlc_theoretical)
        ) * 100.0

        if dev_pct <= 15.0:
            grade = "Excellent (passport)"
        elif dev_pct <= 35.0:
            grade = "Good (moderate)"
        elif dev_pct <= 65.0:
            grade = "Average (thermal bridges)"
        else:
            grade = "Poor (drafts)"

        return grade, dev_pct


class EnergyAccumulator:
    """Manages bounded numerical trapezoidal integration for thermal and electrical energy."""

    def __init__(self) -> None:
        """Initialize accumulators."""
        self.total_heat_absorbed: float = 0.0
        self.total_heat_lost: float = 0.0
        self.ac_thermal_energy_total: float = 0.0
        self.total_ac_heating_energy: float = 0.0
        self.daily_heat_absorbed: float = 0.0
        self.daily_heat_lost: float = 0.0
        self.daily_ac_thermal_energy: float = 0.0
        self.daily_ac_heating_energy: float = 0.0
        self.daily_ac_elec_kwh: float = 0.0
        self.daily_shading_heat_saved_kwh: float = 0.0
        self.daily_shading_saved_elec_kwh: float = 0.0
        self.last_update_time: datetime | None = None
        self.last_daily_reset: datetime | None = None
        self._prev_p_gain: float | None = None
        self._prev_p_hvac: float | None = None
        self._prev_ac_power: float | None = None
        self._prev_p_solar_saved: float | None = None

    @property
    def daily_thermal_balance_kwh(self) -> float:
        """Signed daily thermal balance in kWh (positive = net heating energy)."""
        daily_ac_cooling = max(0.0, self.daily_ac_thermal_energy - self.daily_ac_heating_energy)
        return (
            (self.daily_heat_absorbed - self.daily_heat_lost)
            + self.daily_ac_heating_energy
            - daily_ac_cooling
        )

    @property
    def net_thermal_balance_kwh(self) -> float:
        """Signed all-time thermal balance in kWh (positive = net heating energy)."""
        total_ac_cooling = max(0.0, self.ac_thermal_energy_total - self.total_ac_heating_energy)
        return (
            (self.total_heat_absorbed - self.total_heat_lost)
            + self.total_ac_heating_energy
            - total_ac_cooling
        )

    def reset_integration_anchor(self) -> None:
        """Clear last integration timestamp and trapezoidal history after downtime."""
        self.last_update_time = None
        self._prev_p_gain = None
        self._prev_p_hvac = None
        self._prev_ac_power = None
        self._prev_p_solar_saved = None

    def check_daily_boundary(self, now: datetime) -> bool:
        """Check if date has rolled over and reset daily counters if so."""
        if self.last_daily_reset is not None and now.date() != self.last_daily_reset.date():
            self.reset_daily(now)
            return True
        self.last_daily_reset = now
        return False

    def reset_daily(self, now: datetime | None = None) -> None:
        """Reset daily counters."""
        self.daily_heat_absorbed = 0.0
        self.daily_heat_lost = 0.0
        self.daily_ac_thermal_energy = 0.0
        self.daily_ac_heating_energy = 0.0
        self.daily_ac_elec_kwh = 0.0
        self.daily_shading_heat_saved_kwh = 0.0
        self.daily_shading_saved_elec_kwh = 0.0
        if now:
            self.last_daily_reset = now

    def reset_all(self, now: datetime | None = None) -> None:
        """Reset all accumulators (both all-time and daily)."""
        self.total_heat_absorbed = 0.0
        self.total_heat_lost = 0.0
        self.ac_thermal_energy_total = 0.0
        self.total_ac_heating_energy = 0.0
        self.reset_daily(now)
        self.reset_integration_anchor()

    def integrate_step(
        self,
        now: datetime,
        p_gain: float,
        p_hvac_output: float,
        ac_power: float,
        p_solar: float,
        curtain_g_factor: float,
        curtain_saved_fraction: float,
        curtains_closed: bool,
        is_heating: bool = False,
        cop: float = 3.2,
        p_solar_incident: float | None = None,
    ) -> None:
        """Perform a single bounded trapezoidal integration step (max 60 seconds)."""
        if p_solar_incident is not None:
            incident_solar_w = max(0.0, p_solar_incident)
        elif curtain_g_factor > 0.0:
            incident_solar_w = p_solar / curtain_g_factor
        else:
            incident_solar_w = 0.0

        p_solar_saved = (
            (incident_solar_w * curtain_saved_fraction)
            if (curtains_closed and not is_heating)
            else 0.0
        )

        if self.last_update_time is not None:
            delta_sec = (now - self.last_update_time).total_seconds()
            if delta_sec > 0:
                clamped_sec = min(delta_sec, 60.0)
                delta_hours = clamped_sec / 3600.0

                if self._prev_p_gain is not None:
                    p_heat_absorbed_w = 0.5 * (max(0.0, self._prev_p_gain) + max(0.0, p_gain))
                    p_heat_lost_w = 0.5 * (max(0.0, -self._prev_p_gain) + max(0.0, -p_gain))
                    p_hvac_avg = 0.5 * (self._prev_p_hvac + p_hvac_output)  # type: ignore[operator]
                    p_elec_avg = 0.5 * (self._prev_ac_power + ac_power)  # type: ignore[operator]
                    p_saved_avg = 0.5 * (self._prev_p_solar_saved + p_solar_saved)  # type: ignore[operator]
                else:
                    p_heat_absorbed_w = max(0.0, p_gain)
                    p_heat_lost_w = max(0.0, -p_gain)
                    p_hvac_avg = p_hvac_output
                    p_elec_avg = ac_power
                    p_saved_avg = p_solar_saved

                e_heat_new = (p_heat_absorbed_w * delta_hours) / 1000.0
                e_loss_new = (p_heat_lost_w * delta_hours) / 1000.0
                e_hvac_new = (p_hvac_avg * delta_hours) / 1000.0
                e_ac_elec_new = (p_elec_avg * delta_hours) / 1000.0
                e_shading_saved_new = (p_saved_avg * delta_hours) / 1000.0
                step_cop = cop if cop > 0.0 else 3.2

                self.total_heat_absorbed += e_heat_new
                self.total_heat_lost += e_loss_new
                self.ac_thermal_energy_total += e_hvac_new
                self.daily_heat_absorbed += e_heat_new
                self.daily_heat_lost += e_loss_new
                self.daily_ac_thermal_energy += e_hvac_new
                if is_heating:
                    self.total_ac_heating_energy += e_hvac_new
                    self.daily_ac_heating_energy += e_hvac_new
                self.daily_ac_elec_kwh += e_ac_elec_new
                self.daily_shading_heat_saved_kwh += e_shading_saved_new
                self.daily_shading_saved_elec_kwh += e_shading_saved_new / max(1.0, step_cop)

        self.last_update_time = now
        self._prev_p_gain = p_gain
        self._prev_p_hvac = p_hvac_output
        self._prev_ac_power = ac_power
        self._prev_p_solar_saved = p_solar_saved

    def calculate_financials(
        self,
        electricity_rate: float,
        cop: float,
    ) -> tuple[float, float]:
        """Calculate AC electricity cost and shading monetary savings."""
        ac_energy_cost = self.daily_ac_elec_kwh * electricity_rate
        if self.daily_shading_saved_elec_kwh > 0.0:
            shading_daily_savings = self.daily_shading_saved_elec_kwh * electricity_rate
        elif self.daily_shading_heat_saved_kwh > 0.0:
            cop_for_calc = cop if cop > 0 else 3.2
            shading_saved_elec_kwh = self.daily_shading_heat_saved_kwh / max(1.0, cop_for_calc)
            shading_daily_savings = shading_saved_elec_kwh * electricity_rate
        else:
            shading_daily_savings = 0.0
        return ac_energy_cost, shading_daily_savings


class ClimateAdvisor:
    """Evaluates enthalpy-economizer and shading recommendations."""

    @staticmethod
    def evaluate(
        t_in: float,
        t_out: float,
        window_is_open: bool,
        is_heating: bool,
        is_daylight: bool,
        p_solar_direct: float,
        p_solar: float,
        solar_val: float,
        sun_is_direct: bool,
        curtains_closed: bool,
        h_in_kj_kg: float | None = None,
        h_out_kj_kg: float | None = None,
        dew_point_in_c: float | None = None,
        dew_point_out_c: float | None = None,
        has_enthalpy: bool = False,
        radiative_overheating: bool = False,
    ) -> tuple[bool, bool]:
        """Evaluate open window (enthalpy economizer when RH available) and close curtains advice."""
        temp_ok = bool(
            (t_out < t_in - 1.0)
            and (t_in >= 22.0)
            and not window_is_open
            and not is_heating
        )

        if has_enthalpy and h_in_kj_kg is not None and h_out_kj_kg is not None:
            enthalpy_ok = h_out_kj_kg < (h_in_kj_kg - 1.5)
            dew_point_ok = True
            if dew_point_out_c is not None and dew_point_out_c >= 18.0:
                if dew_point_in_c is None or dew_point_out_c > (dew_point_in_c + 1.5):
                    dew_point_ok = False
            rec_open_window = bool(temp_ok and enthalpy_ok and dew_point_ok)
        else:
            rec_open_window = temp_ok

        rec_close_curtains = bool(
            is_daylight
            and (
                (p_solar_direct > 50.0)
                or (p_solar > 100.0)
                or (solar_val >= 200.0 and sun_is_direct)
                or radiative_overheating
            )
            and not curtains_closed
            and not is_heating
        )

        return rec_open_window, rec_close_curtains


@dataclass
class EngineCycleInputs:
    """Aggregated cycle inputs for ThermalEngine."""

    now: datetime
    t_in: float
    t_out: float
    t_ac_exit: float | None
    rh_in: float
    rh_out: float
    solar_irradiance: float
    ac_power: float
    window_is_open: bool
    curtains_closed: bool
    curtains_note: str | None
    curtain_type: str
    wind_speed_ms: float
    wind_dir_deg: float
    window_azimuth: float
    sun_elevation_deg: float
    sun_azimuth_deg: float
    has_sun_position: bool
    is_heating: bool
    hvac_mode: str
    illuminance_lux: float | None
    has_window_sensor: bool
    has_illuminance_sensor: bool
    has_wind_speed_sensor: bool
    has_wind_dir_sensor: bool
    has_t_ac_exit_sensor: bool
    has_rh_in_sensor: bool
    has_rh_out_sensor: bool
    electricity_rate: float
    use_empirical_hlc: bool
    ac_max_cooling: float
    ac_airflow: float
    internal_heat_gain: float = 0.0
    t_comfort_target: float = 23.0
    cloud_coverage_pct: float | None = None
    elevation_m: float = 0.0
    glazing_type: str = DEFAULT_GLAZING_TYPE
    day_of_year: int | None = None
    internal_power_sensor_w: float = 0.0
    has_internal_power_sensor: bool = False
    t_adjacent: float | None = None
    has_t_adjacent: bool = False


@dataclass
class EngineCycleOutput:
    """Aggregated output from a cycle calculation."""

    data: dict[str, Any]
    extra_attributes: dict[str, dict[str, Any]]
    result: ThermalCalculationResult
    dt_dt_c_per_h: float
    insulation_grade: str
    dev_pct: float


class ThermalEngine:
    """Core domain coordinator orchestrating history, calibration, physics, accumulators, and advice."""

    def __init__(self, geometry: RoomGeometry) -> None:
        """Initialize the thermal engine."""
        self.geometry = geometry
        self.history_tracker = ThermalHistoryTracker()
        self.calibrator = InsulationCalibrator(geometry.hlc_theoretical)
        self.accumulator = EnergyAccumulator()
        self.advisor = ClimateAdvisor()
        self.ukf = ThermalUKF(initial_t_air=20.0, initial_hlc=geometry.hlc_theoretical)
        self._ukf_initialized: bool = False
        self._last_ukf_time: datetime | None = None
        self._rate_history: deque[tuple[datetime, float]] = deque(maxlen=288)
        self._prbc_active: bool = False
        self._prbc_mode: str = "idle"
        self._prbc_offset_c: float = 0.0
        self._prbc_target_c: float = 23.0
        self._prbc_reason: str = ""
        self._prbc_last_transition: datetime | None = None
        self._last_cycle_output: EngineCycleOutput | None = None
        self._last_cycle_inputs: EngineCycleInputs | None = None

    def _update_rate_history(self, now: datetime, rate: float) -> tuple[float | None, float | None]:
        """Track rolling 24h electricity tariff history and return (min_24h, max_24h)."""
        if rate >= 0.0:
            if not self._rate_history or (now - self._rate_history[-1][0]).total_seconds() >= 60.0:
                self._rate_history.append((now, rate))
            elif abs(rate - self._rate_history[-1][1]) >= 0.01:
                self._rate_history[-1] = (now, rate)
        cutoff = now - timedelta(hours=24)
        while self._rate_history and self._rate_history[0][0] < cutoff:
            self._rate_history.popleft()
        if len(self._rate_history) < 2:
            return None, None
        rates = [r for _, r in self._rate_history]
        return min(rates), max(rates)

    def build_diagnostic_report(self) -> dict[str, Any]:
        """Return a structured read-only JSON report suitable for HA Assist / MCP tools."""
        out = self._last_cycle_output
        inp = self._last_cycle_inputs
        if out is None or inp is None:
            return {
                "status": "initializing",
                "summary": "Thermal Balance has not completed its first calculation cycle yet.",
            }
        res = out.result
        cm = res.comfort
        drivers = {
            "walls": res.p_wall,
            "ventilation_infiltration": res.p_vent,
            "solar": res.p_solar,
            "internal": res.p_internal,
            "adjacent": res.p_adjacent,
            "sky_lwr": res.p_lwr,
        }
        primary_name, primary_val = max(drivers.items(), key=lambda kv: abs(kv[1]))
        direction_word = "heating" if res.p_net > 20.0 else ("cooling" if res.p_net < -20.0 else "equilibrium")
        mode_word = "heating" if inp.is_heating else "cooling"
        t_op = cm.t_operative_c if cm is not None else inp.t_in
        summary = (
            f"Room is in {mode_word} mode (air {inp.t_in:.1f} C, operative {t_op:.1f} C, "
            f"net {res.p_net:+.0f} W, trend {direction_word}). "
            f"Primary environmental driver: {primary_name} ({primary_val:+.0f} W)."
        )
        glazing_spec = GLAZING_SPECS.get(inp.glazing_type, GLAZING_SPECS["standard_double"])
        r_eq = 1.0 / max(0.5, res.hlc_closed)
        tau_h = self.geometry.tau_hours(res.hlc_closed)
        return {
            "status": "ok",
            "summary": summary,
            "mode": mode_word,
            "temperatures": {
                "indoor_air_c": round(inp.t_in, 1),
                "outdoor_c": round(inp.t_out, 1),
                "mass_c": round(self.ukf.t_mass_c, 1),
                "operative_c": round(t_op, 1),
                "mrt_c": round(cm.t_mrt_c, 1) if cm is not None else round(inp.t_in, 1),
                "window_surface_c": round(cm.t_window_surface_c, 1) if cm is not None else None,
                "equilibrium_c": round(res.t_equilibrium, 1),
            },
            "comfort": {
                "pmv": round(cm.pmv, 2) if cm is not None else None,
                "ppd_pct": round(cm.ppd_pct, 1) if cm is not None else None,
                "category": cm.comfort_category if cm is not None else None,
                "radiant_asymmetry_k": round(cm.radiant_asymmetry_k, 1) if cm is not None else None,
                "radiative_overheating": bool(cm.radiative_overheating) if cm is not None else False,
            },
            "heat_balance_w": {
                "env_total": round(res.p_env, 1),
                "walls": round(res.p_wall, 1),
                "ventilation_infiltration": round(res.p_vent, 1),
                "solar": round(res.p_solar, 1),
                "internal": round(res.p_internal, 1),
                "adjacent": round(res.p_adjacent, 1),
                "sky_lwr": round(res.p_lwr, 1),
                "hvac_output": round(res.p_hvac_output, 1),
                "net_balance": round(res.p_net, 1),
                "ukf_disturbance": round(self.ukf.q_disturbance_w, 1),
            },
            "primary_driver": {
                "source": primary_name,
                "power_w": round(primary_val, 1),
            },
            "recommendations": {
                "open_window": bool(out.data.get(BINARY_SENSOR_RECOMMEND_OPEN_WINDOW)),
                "close_curtains": bool(out.data.get(BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS)),
                "precool_preheat": bool(out.data.get(BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT)),
                "condensation_mold_risk": bool(out.data.get(BINARY_SENSOR_CONDENSATION_MOLD_RISK)),
                "prbc_mode": self._prbc_mode,
                "prbc_offset_c": self._prbc_offset_c,
            },
            "emhass_parameters": {
                "r_eq_k_w": round(r_eq, 4),
                "c_total_wh_k": round(self.geometry.c_total, 1),
                "tau_hours": round(tau_h, 2),
                "effective_solar_aperture_m2": round(self.geometry.effective_solar_aperture(glazing_spec.g0), 2),
                "hlc_closed_w_k": round(res.hlc_closed, 2),
                "ukf_k_w_k": round(self.ukf.k_est_w_k, 2),
            },
        }

    def process_cycle(self, inputs: EngineCycleInputs) -> EngineCycleOutput:
        """Execute a full thermodynamic evaluation and update state."""
        now = inputs.now

        # 1. Date boundary check
        self.accumulator.check_daily_boundary(now)

        # 2. Temperature derivative dT/dt estimation
        dt_dt_c_per_h = self.history_tracker.update(now, inputs.t_in)

        # 3. Build model inputs
        model_inputs = ThermodynamicInputs(
            t_in=inputs.t_in,
            t_out=inputs.t_out,
            solar_irradiance=inputs.solar_irradiance,
            ac_power=inputs.ac_power,
            t_ac_exit=inputs.t_ac_exit if inputs.has_t_ac_exit_sensor else None,
            rh_in=inputs.rh_in,
            rh_out=inputs.rh_out,
            window_is_open=inputs.window_is_open,
            curtains_closed=inputs.curtains_closed,
            curtain_type=inputs.curtain_type,
            wind_speed_ms=inputs.wind_speed_ms,
            wind_dir_deg=inputs.wind_dir_deg,
            window_azimuth=inputs.window_azimuth,
            sun_elevation_deg=inputs.sun_elevation_deg,
            sun_azimuth_deg=inputs.sun_azimuth_deg,
            is_heating=inputs.is_heating,
            hvac_mode=inputs.hvac_mode,
            has_rh_in=inputs.has_rh_in_sensor,
            has_rh_out=inputs.has_rh_out_sensor,
            has_t_ac_exit=inputs.has_t_ac_exit_sensor,
            has_wind_speed=inputs.has_wind_speed_sensor,
            has_wind_dir=inputs.has_wind_dir_sensor,
            has_sun_position=inputs.has_sun_position,
            internal_heat_gain=inputs.internal_heat_gain,
            t_comfort_target=inputs.t_comfort_target,
            cloud_coverage_pct=inputs.cloud_coverage_pct,
            elevation_m=inputs.elevation_m,
            glazing_type=inputs.glazing_type,
            day_of_year=inputs.day_of_year if inputs.day_of_year is not None else now.timetuple().tm_yday,
            internal_power_sensor_w=inputs.internal_power_sensor_w,
            has_internal_power_sensor=inputs.has_internal_power_sensor,
            t_adjacent=inputs.t_adjacent,
            has_t_adjacent=inputs.has_t_adjacent,
        )

        # 4. Calibration of Heat Loss Coefficient (empirical K-factor)
        if not self._ukf_initialized:
            self.ukf.reset(inputs.t_in, self.calibrator.empirical_k_val)
            self._ukf_initialized = True
            self._last_ukf_time = now

        recent_drop_rate = self.history_tracker.recent_drop_rate_c_per_min(now)
        hlc_closed = self.calibrator.calibrate(
            now=now,
            geometry=self.geometry,
            inputs=model_inputs,
            dt_dt_c_per_h=dt_dt_c_per_h,
            ac_max_cooling=inputs.ac_max_cooling,
            ac_airflow=inputs.ac_airflow,
            use_empirical_hlc=inputs.use_empirical_hlc,
            history_span_sec=self.history_tracker.span_seconds,
            recent_drop_rate_c_per_min=recent_drop_rate,
            has_window_sensor=inputs.has_window_sensor,
            ukf_disturbance_w=self.ukf.q_disturbance_w,
        )

        grade, dev_pct = self.calibrator.get_grade(self.geometry.hlc_theoretical)

        # 5. Core thermodynamic physics calculation (uses live 2R2C mass node temperature)
        result: ThermalCalculationResult = calculate_thermal_balance(
            self.geometry,
            model_inputs,
            inputs.ac_max_cooling,
            inputs.ac_airflow,
            hlc_closed,
            t_mass_c=self.ukf.t_mass_c,
        )

        # 5b. Advance compact 4-state 2R2C UKF [T_air, T_mass, K, Q_dist]
        dt_ukf_sec = (
            (now - self._last_ukf_time).total_seconds()
            if self._last_ukf_time is not None
            else 0.0
        )
        if dt_ukf_sec >= 1.0:
            freeze_k = inputs.window_is_open or self.calibrator.calibration_mode in (
                "window_open",
                "auto_window_open",
                "defrost_gating",
            )
            p_hvac_signed = result.p_heating if inputs.is_heating else -result.p_cooling_sensible
            p_vent_other = result.p_adjacent + result.p_lwr + (0.0 if inputs.window_is_open else result.p_vent)
            hlc_vent_open = result.hlc_vent if inputs.window_is_open else 0.0
            self.ukf.step(
                dt_sec=min(dt_ukf_sec, 300.0),
                t_air_meas=inputs.t_in,
                geometry=self.geometry,
                t_out=inputs.t_out,
                p_vent_other=p_vent_other,
                p_solar=result.p_solar,
                p_internal=result.p_internal,
                p_hvac_signed=p_hvac_signed,
                freeze_k=freeze_k,
                hlc_vent_open=hlc_vent_open,
            )
            self._last_ukf_time = now

        # 6. Energy accumulators integration
        self.accumulator.integrate_step(
            now=now,
            p_gain=result.p_gain,
            p_hvac_output=result.p_hvac_output,
            ac_power=inputs.ac_power,
            p_solar=result.p_solar,
            curtain_g_factor=result.curtain_g_factor,
            curtain_saved_fraction=result.curtain_saved_fraction,
            curtains_closed=inputs.curtains_closed,
            is_heating=inputs.is_heating,
            cop=result.cop,
            p_solar_incident=result.p_solar_incident,
        )

        daily_balance = self.accumulator.daily_thermal_balance_kwh
        net_balance = self.accumulator.net_thermal_balance_kwh

        # 7. Financial calculations
        ac_energy_cost, shading_daily_savings = self.accumulator.calculate_financials(
            electricity_rate=inputs.electricity_rate,
            cop=result.cop,
        )

        # 8. Smart advice & recommendations (enthalpy economizer when both RH available)
        is_daylight = (inputs.solar_irradiance > 10.0) or (inputs.sun_elevation_deg > 0.0)
        has_enthalpy = bool(inputs.has_rh_in_sensor and inputs.has_rh_out_sensor)
        h_in = result.ac_performance.enthalpy_in_kj_kg
        h_out = result.ac_performance.enthalpy_out_kj_kg
        dp_in = result.ac_performance.dew_point_in
        dp_out = result.ac_performance.dew_point_out

        temp_ok_for_window = bool(
            (inputs.t_out < inputs.t_in - 1.0)
            and (inputs.t_in >= 22.0)
            and not inputs.window_is_open
            and not inputs.is_heating
        )
        cm_comfort = result.comfort
        radiative_overheating = bool(cm_comfort is not None and cm_comfort.radiative_overheating)
        rec_open_window, rec_close_curtains = self.advisor.evaluate(
            t_in=inputs.t_in,
            t_out=inputs.t_out,
            window_is_open=inputs.window_is_open,
            is_heating=inputs.is_heating,
            is_daylight=is_daylight,
            p_solar_direct=result.p_solar_direct,
            p_solar=result.p_solar,
            solar_val=inputs.solar_irradiance,
            sun_is_direct=result.sun_is_direct,
            curtains_closed=inputs.curtains_closed,
            h_in_kj_kg=h_in,
            h_out_kj_kg=h_out,
            dew_point_in_c=dp_in,
            dew_point_out_c=dp_out,
            has_enthalpy=has_enthalpy,
            radiative_overheating=radiative_overheating,
        )
        blocked_by_humidity = bool(has_enthalpy and temp_ok_for_window and not rec_open_window)

        cm = result.condensation_mold
        condensation_mold_risk_active = bool(inputs.has_rh_in_sensor and cm is not None and cm.is_at_risk)

        # 8b. EMHASS parameters & PRBC tariff advisor (15-min anti-short-cycle guard)
        r_eq = 1.0 / max(0.5, result.hlc_closed)
        c_total = self.geometry.c_total
        tau_hours = self.geometry.tau_hours(result.hlc_closed)
        glazing_spec = GLAZING_SPECS.get(inputs.glazing_type, GLAZING_SPECS["standard_double"])
        solar_aperture = self.geometry.effective_solar_aperture(glazing_spec.g0)

        rate_min_24h, rate_max_24h = self._update_rate_history(now, inputs.electricity_rate)
        prbc = evaluate_prbc_precool_preheat(
            hour_local=now.hour,
            t_in=inputs.t_in,
            t_out=inputs.t_out,
            t_target=inputs.t_comfort_target,
            p_solar=result.p_solar,
            is_heating=inputs.is_heating,
            tau_hours=tau_hours,
            current_rate=inputs.electricity_rate,
            rate_min_24h=rate_min_24h,
            rate_max_24h=rate_max_24h,
        )
        if self._prbc_last_transition is None:
            self._prbc_active = prbc.recommend
            self._prbc_mode = prbc.mode
            self._prbc_offset_c = prbc.setpoint_offset_c
            self._prbc_target_c = prbc.target_temp_c
            self._prbc_reason = prbc.reason
            self._prbc_last_transition = now
        elif prbc.recommend != self._prbc_active:
            if (now - self._prbc_last_transition).total_seconds() >= 900.0:
                self._prbc_active = prbc.recommend
                self._prbc_mode = prbc.mode
                self._prbc_offset_c = prbc.setpoint_offset_c
                self._prbc_target_c = prbc.target_temp_c
                self._prbc_reason = prbc.reason
                self._prbc_last_transition = now
        else:
            self._prbc_mode = prbc.mode
            self._prbc_offset_c = prbc.setpoint_offset_c
            self._prbc_target_c = prbc.target_temp_c
            self._prbc_reason = prbc.reason

        t_operative_val = cm_comfort.t_operative_c if cm_comfort is not None else inputs.t_in

        # 9. Format sensor state dictionary
        data: dict[str, Any] = {
            SENSOR_INSTANT_HEAT_GAIN: round(result.p_gain, 0),
            SENSOR_AC_HEAT_OUTPUT: round(result.p_hvac_output, 0),
            SENSOR_INSTANT_NET_BALANCE: round(result.p_net, 0),
            SENSOR_AC_CARNOT_COP: round(result.cop, 2),
            SENSOR_TIME_TO_1DEG: round(min(600.0, result.time_to_1deg_min), 0),
            SENSOR_DAILY_THERMAL_BALANCE: round(daily_balance, 3),
            SENSOR_NET_THERMAL_BALANCE: round(net_balance, 3),
            SENSOR_TOTAL_HEAT_ABSORBED: round(self.accumulator.total_heat_absorbed, 3),
            SENSOR_TOTAL_HEAT_LOST: round(self.accumulator.total_heat_lost, 3),
            SENSOR_AC_THERMAL_ENERGY_TOTAL: round(self.accumulator.ac_thermal_energy_total, 3),
            SENSOR_AC_CONDENSATION_RATE: round(result.condensation_rate_lh, 2),
            SENSOR_EMPIRICAL_K_FACTOR: round(self.calibrator.empirical_k_val, 2),
            SENSOR_TEMP_CHANGE_RATE: round(dt_dt_c_per_h, 3),
            SENSOR_EQUILIBRIUM_TEMPERATURE: round(result.t_equilibrium, 1),
            SENSOR_REQUIRED_AC_POWER: round(result.p_required_hvac, 0),
            SENSOR_AC_ENERGY_COST: round(ac_energy_cost, 2),
            SENSOR_SHADING_DAILY_SAVINGS: round(shading_daily_savings, 2),
            SENSOR_OPERATIVE_TEMPERATURE: round(t_operative_val, 1),
            SENSOR_THERMAL_RESISTANCE_R: round(r_eq, 4),
            SENSOR_THERMAL_CAPACITY_C: round(c_total, 1),
            SENSOR_THERMAL_TIME_CONSTANT_TAU: round(tau_hours, 1),
            SENSOR_EFFECTIVE_SOLAR_APERTURE: round(solar_aperture, 2),
            BINARY_SENSOR_RECOMMEND_OPEN_WINDOW: rec_open_window,
            BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS: rec_close_curtains,
            BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY: bool(result.is_capacity_insufficient),
            BINARY_SENSOR_CONDENSATION_MOLD_RISK: condensation_mold_risk_active,
            BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT: bool(self._prbc_active),
        }

        # 10. Format entity extra attributes
        window_mode = "sensor" if inputs.has_window_sensor else "no_sensor"
        curtains_state = "Closed" if inputs.curtains_closed else "Open"

        extra_attributes: dict[str, dict[str, Any]] = {
            SENSOR_INSTANT_HEAT_GAIN: {
                "p_solar_w": round(result.p_solar, 1),
                "p_solar_direct_w": round(result.p_solar_direct, 1),
                "p_solar_diffuse_w": round(result.p_solar_diffuse, 1),
                "p_solar_incident_w": round(result.p_solar_incident, 1),
                "p_solar_transmitted_w": round(result.p_solar_transmitted, 1),
                "p_solar_secondary_inward_w": round(result.p_solar_secondary_inward, 1),
                "effective_shgc_direct": round(result.effective_shgc_direct, 3),
                "glazing_type": result.glazing_type,
                "air_density_kg_m3": round(result.air_density_kg_m3, 3),
                "elevation_m": round(inputs.elevation_m, 1),
                "p_internal_w": round(result.p_internal, 1),
                "p_internal_baseline_w": round(result.p_internal_baseline, 1),
                "p_internal_sensor_w": round(result.p_internal_sensor, 1),
                "p_adjacent_w": round(result.p_adjacent, 1),
                "t_adjacent_c": round(inputs.t_adjacent, 1) if (inputs.has_t_adjacent and inputs.t_adjacent is not None) else None,
                "p_lwr_w": round(result.p_lwr, 1),
                "t_sky_c": round(result.t_sky_c, 1) if result.t_sky_c is not None else None,
                "q_lwr_surf_wm2": round(result.q_lwr_surf_wm2, 1),
                "infiltration_ach": round(result.infiltration_ach, 3),
                "solar_aoi_deg": round(result.solar_aoi_deg, 1) if result.solar_aoi_deg is not None else None,
                "solar_cos_aoi": round(result.solar_cos_aoi, 3),
                "sun_is_direct_to_window": result.sun_is_direct,
                "sun_elevation_deg": round(inputs.sun_elevation_deg, 1) if inputs.has_sun_position else None,
                "sun_azimuth_deg": round(inputs.sun_azimuth_deg, 1) if inputs.has_sun_position else None,
                "p_wall_w": round(result.p_wall, 1),
                "p_trans_w": round(result.p_trans, 1),
                "p_vent_w": round(result.p_vent, 1),
                "p_env_w": round(result.p_env, 1),
                "p_gain_w": round(result.p_gain, 1),
                "p_loss_w": round(result.p_loss, 1),
                "hlc_w_k": round(result.hlc_total, 2),
                "window_is_open": inputs.window_is_open,
                "window_mode": window_mode,
                "curtains_closed": inputs.curtains_closed,
                "curtains_state": curtains_state,
                "curtains_note": inputs.curtains_note,
                "curtain_type": inputs.curtain_type,
                "curtain_saved_percent": int(round(result.curtain_saved_fraction * 100)),
                "curtain_glass_reduce_percent": int(round((0.70 - result.curtain_g_factor) / 0.70 * 100)),
                "illuminance_lux": round(inputs.illuminance_lux, 1) if inputs.illuminance_lux is not None else None,
                "g_solar_factor": result.curtain_g_factor,
                "wind_speed_ms": round(inputs.wind_speed_ms, 2) if inputs.has_wind_speed_sensor else None,
                "wind_dir_deg": round(inputs.wind_dir_deg, 1) if inputs.has_wind_dir_sensor else None,
                "window_azimuth": round(inputs.window_azimuth, 1),
                "ventilation_ach": round(result.ventilation_ach, 2),
                "recommend_open_window": rec_open_window,
                "recommend_close_curtains": rec_close_curtains,
            },
            SENSOR_INSTANT_NET_BALANCE: {
                "p_env_w": round(result.p_env, 1),
                "p_cooling_w": round(result.p_cooling, 1),
                "p_heating_w": round(result.p_heating, 1),
                "p_hvac_output_w": round(result.p_hvac_output, 1),
                "p_wall_w": round(result.p_wall, 1),
                "p_vent_w": round(result.p_vent, 1),
                "hlc_w_k": round(result.hlc_total, 2),
                "window_is_open": inputs.window_is_open,
                "is_heating": inputs.is_heating,
                "hvac_mode": inputs.hvac_mode,
            },
            SENSOR_TIME_TO_1DEG: {
                "direction": result.direction,
                "direction_text": result.direction_text,
            },
            SENSOR_AC_HEAT_OUTPUT: {
                "is_heating": inputs.is_heating,
                "hvac_mode": inputs.hvac_mode,
                "mode": "heating" if inputs.is_heating else "cooling",
                "p_heating_w": round(result.p_heating, 1),
                "p_cooling_w": round(result.p_cooling, 1),
                "delta_t_ac_c": round(result.ac_performance.delta_t_ac, 1),
                "ac_exit_temperature_c": round(result.ac_performance.t_ac_exit, 1),
                "ac_calc_exit_temperature_c": round(result.ac_performance.t_ac_exit_calc, 1),
                "sensible_cooling_w": round(result.p_cooling_sensible, 1),
                "latent_cooling_w": round(result.p_cooling_latent, 1),
                "shr_percent": round(result.ac_performance.shr * 100, 1),
                "inverter_plr": round(result.ac_performance.plr, 3),
                "inverter_plf": round(result.ac_performance.plf, 3),
                "coil_adp_c": round(result.ac_performance.t_adp_c, 1) if result.ac_performance.t_adp_c is not None else None,
                "coil_bypass_factor": round(result.ac_performance.bypass_factor, 3),
                "indoor_dew_point_c": round(result.ac_performance.dew_point_in, 1) if result.ac_performance.dew_point_in is not None else None,
                "outdoor_dew_point_c": round(result.ac_performance.dew_point_out, 1) if result.ac_performance.dew_point_out is not None else None,
                "air_enthalpy_in_kj_kg": round(result.ac_performance.enthalpy_in_kj_kg, 2),
                "ac_airflow_m3h": round(inputs.ac_airflow, 1),
                "has_measured_exit_sensor": inputs.has_t_ac_exit_sensor,
            },
            SENSOR_DAILY_THERMAL_BALANCE: {
                "daily_heat_absorbed": round(self.accumulator.daily_heat_absorbed, 3),
                "daily_heat_lost": round(self.accumulator.daily_heat_lost, 3),
                "daily_ac_thermal_energy": round(self.accumulator.daily_ac_thermal_energy, 3),
                "daily_ac_heating_energy": round(self.accumulator.daily_ac_heating_energy, 3),
                "daily_ac_elec_kwh": round(self.accumulator.daily_ac_elec_kwh, 3),
                "daily_shading_heat_saved_kwh": round(self.accumulator.daily_shading_heat_saved_kwh, 3),
                "daily_shading_saved_elec_kwh": round(self.accumulator.daily_shading_saved_elec_kwh, 4),
            },
            SENSOR_NET_THERMAL_BALANCE: {
                "total_heat_absorbed": round(self.accumulator.total_heat_absorbed, 3),
                "total_heat_lost": round(self.accumulator.total_heat_lost, 3),
                "ac_thermal_energy_total": round(self.accumulator.ac_thermal_energy_total, 3),
                "total_ac_heating_energy": round(self.accumulator.total_ac_heating_energy, 3),
            },
            SENSOR_EMPIRICAL_K_FACTOR: {
                "theoretical_hlc_w_k": round(self.geometry.hlc_theoretical, 2),
                "active_hlc_w_k": round(hlc_closed, 2),
                "deviation_percent": round(dev_pct, 1),
                "insulation_grade": grade,
                "auto_calibrated": inputs.use_empirical_hlc and self.calibrator.samples_count >= 5,
                "samples_count": self.calibrator.samples_count,
                "calibration_mode": self.calibrator.calibration_mode,
                "integral_window_min": round(self.calibrator.integral_window_min, 1),
                "auto_window_detected": self.calibrator.auto_window_detected,
                "ukf_k_w_k": round(self.ukf.k_est_w_k, 2),
                "q_disturbance_w": round(self.ukf.q_disturbance_w, 1),
                "t_mass_c": round(self.ukf.t_mass_c, 2),
                "tau_hours": round(tau_hours, 1),
            },
            SENSOR_OPERATIVE_TEMPERATURE: {
                "t_air_c": round(inputs.t_in, 1),
                "t_mrt_c": round(cm_comfort.t_mrt_c, 1) if cm_comfort is not None else round(inputs.t_in, 1),
                "t_mass_c": round(self.ukf.t_mass_c, 1),
                "t_window_surface_c": round(cm_comfort.t_window_surface_c, 1) if cm_comfort is not None else None,
                "radiant_asymmetry_k": round(cm_comfort.radiant_asymmetry_k, 1) if cm_comfort is not None else None,
                "pmv": round(cm_comfort.pmv, 2) if cm_comfort is not None else None,
                "ppd_pct": round(cm_comfort.ppd_pct, 1) if cm_comfort is not None else None,
                "comfort_category": cm_comfort.comfort_category if cm_comfort is not None else None,
                "clo": cm_comfort.clo if cm_comfort is not None else None,
                "radiative_overheating": radiative_overheating,
                "q_disturbance_w": round(self.ukf.q_disturbance_w, 1),
            },
            SENSOR_THERMAL_TIME_CONSTANT_TAU: {
                "r_eq_k_w": round(r_eq, 4),
                "c_total_wh_k": round(c_total, 1),
                "c_air_wh_k": round(self.geometry.c_air, 1),
                "c_mass_wh_k": round(self.geometry.c_mass, 1),
                "tau_hours": round(tau_hours, 2),
                "effective_solar_aperture_m2": round(solar_aperture, 2),
                "hlc_w_k": round(result.hlc_closed, 2),
                "ukf_k_w_k": round(self.ukf.k_est_w_k, 2),
                "q_disturbance_w": round(self.ukf.q_disturbance_w, 1),
            },
            SENSOR_TEMP_CHANGE_RATE: {
                "dt_dt_c_per_h": round(dt_dt_c_per_h, 3),
                "p_storage_w": round(self.calibrator.p_storage_w, 1),
                "p_wall_dynamic_w": round(self.calibrator.p_wall_dynamic_w, 1),
            },
            BINARY_SENSOR_RECOMMEND_OPEN_WINDOW: {
                "enthalpy_in_kj_kg": round(h_in, 2) if has_enthalpy else None,
                "enthalpy_out_kj_kg": round(h_out, 2) if has_enthalpy else None,
                "dew_point_in_c": round(dp_in, 1) if dp_in is not None else None,
                "dew_point_out_c": round(dp_out, 1) if dp_out is not None else None,
                "enthalpy_economizer_active": has_enthalpy,
                "blocked_by_humidity": blocked_by_humidity,
            },
            BINARY_SENSOR_CONDENSATION_MOLD_RISK: {
                "window_surface_temp_c": round(cm.t_surface_c, 1) if cm is not None else None,
                "f_rsi": round(cm.f_rsi, 3) if cm is not None else None,
                "indoor_dew_point_c": round(cm.dew_point_in_c, 1) if (inputs.has_rh_in_sensor and cm is not None) else None,
                "surface_rh_pct": round(cm.surface_rh_pct, 1) if (inputs.has_rh_in_sensor and cm is not None) else None,
                "critical_mold_temp_c": round(cm.t_critical_mold_c, 1) if (inputs.has_rh_in_sensor and cm is not None) else None,
                "condensation_risk": bool(inputs.has_rh_in_sensor and cm is not None and cm.condensation_risk),
                "mold_risk": bool(inputs.has_rh_in_sensor and cm is not None and cm.mold_risk),
                "has_rh_in_sensor": inputs.has_rh_in_sensor,
            },
            BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS: {
                "radiative_overheating": radiative_overheating,
                "t_window_surface_c": round(cm_comfort.t_window_surface_c, 1) if cm_comfort is not None else None,
                "radiant_asymmetry_k": round(cm_comfort.radiant_asymmetry_k, 1) if cm_comfort is not None else None,
                "t_operative_c": round(t_operative_val, 1),
            },
            BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT: {
                "mode": self._prbc_mode,
                "recommended_setpoint_offset_c": self._prbc_offset_c,
                "recommended_target_temp_c": round(self._prbc_target_c, 1),
                "tau_hours": round(tau_hours, 2),
                "current_rate": round(inputs.electricity_rate, 3),
                "reason": self._prbc_reason,
                "min_hold_minutes": 15,
            },
        }

        cycle_output = EngineCycleOutput(
            data=data,
            extra_attributes=extra_attributes,
            result=result,
            dt_dt_c_per_h=dt_dt_c_per_h,
            insulation_grade=grade,
            dev_pct=dev_pct,
        )
        self._last_cycle_output = cycle_output
        self._last_cycle_inputs = inputs
        return cycle_output
