"""Diagnostics support for Thermal Balance integration."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .coordinator import ThermalBalanceCoordinator

TO_REDACT: list[str] = []


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator: ThermalBalanceCoordinator = entry.runtime_data

    return {
        "entry_data": async_redact_data(entry.data, TO_REDACT),
        "entry_options": async_redact_data(entry.options, TO_REDACT),
        "geometry": {
            "room_area": coordinator.geometry.room_area,
            "ceiling_height": coordinator.geometry.ceiling_height,
            "window_area": coordinator.geometry.window_area,
            "external_walls_fraction": coordinator.geometry.external_walls_fraction,
            "u_wall": coordinator.geometry.u_wall,
            "u_window": coordinator.geometry.u_window,
            "glazing_type": coordinator.glazing_type,
            "elevation_m": coordinator.elevation_m,
            "volume_m3": coordinator.geometry.volume,
            "a_internal_wall_m2": coordinator.geometry.a_internal_wall,
            "hlc_adjacent_w_k": coordinator.geometry.hlc_adjacent,
            "c_total_wh_k": coordinator.geometry.c_total,
            "hlc_theoretical_w_k": coordinator.geometry.hlc_theoretical,
        },
        "coordinator_state": {
            "hlc_closed": coordinator.hlc_closed,
            "empirical_k_val": coordinator.empirical_k_val,
            "k_samples_count": coordinator._k_samples_count,
            "use_empirical_hlc": coordinator.use_empirical_hlc,
            "curtain_type": coordinator.curtain_type,
            "electricity_rate": coordinator.electricity_rate,
            "currency_symbol": coordinator.currency_symbol,
            "window_is_open": coordinator.window_is_open,
            "curtains_closed": coordinator.curtains_closed,
            "internal_heat_gain": coordinator.internal_heat_gain,
            "internal_power_val": coordinator.internal_power_val,
            "t_adjacent_val": coordinator.t_adjacent_val,
            "dt_dt_c_per_h": coordinator.dt_dt_c_per_h,
            "p_storage_w": coordinator.p_storage_w,
            "p_wall_dynamic_w": coordinator.p_wall_dynamic_w,
            "calibration_mode": coordinator.engine.calibrator.calibration_mode,
            "integral_window_min": round(coordinator.engine.calibrator.integral_window_min, 1),
            "auto_window_detected": coordinator.engine.calibrator.auto_window_detected,
        },
        "accumulators": {
            "total_heat_absorbed_kwh": coordinator.total_heat_absorbed,
            "total_heat_lost_kwh": coordinator.total_heat_lost,
            "ac_thermal_energy_total_kwh": coordinator.ac_thermal_energy_total,
            "total_ac_heating_energy_kwh": coordinator.total_ac_heating_energy,
            "daily_heat_absorbed_kwh": coordinator.daily_heat_absorbed,
            "daily_heat_lost_kwh": coordinator.daily_heat_lost,
            "daily_ac_thermal_energy_kwh": coordinator.daily_ac_thermal_energy,
            "daily_ac_heating_energy_kwh": coordinator.daily_ac_heating_energy,
            "daily_ac_elec_kwh": coordinator.daily_ac_elec_kwh,
            "daily_shading_heat_saved_kwh": coordinator.daily_shading_heat_saved_kwh,
            "daily_shading_saved_elec_kwh": coordinator.daily_shading_saved_elec_kwh,
        },
        "ukf_state": {
            "t_air_c": round(coordinator.engine.ukf.t_air_c, 2),
            "t_mass_c": round(coordinator.engine.ukf.t_mass_c, 2),
            "ukf_k_w_k": round(coordinator.engine.ukf.k_est_w_k, 2),
            "q_disturbance_w": round(coordinator.engine.ukf.q_disturbance_w, 1),
        },
        "emhass_parameters": {
            "r_eq_k_w": round(1.0 / max(0.5, coordinator.hlc_closed), 4),
            "c_total_wh_k": round(coordinator.geometry.c_total, 1),
            "tau_hours": round(coordinator.geometry.tau_hours(coordinator.hlc_closed), 2),
            "effective_solar_aperture_m2": round(coordinator.geometry.effective_solar_aperture(), 2),
        },
        "data": coordinator.data,
        "extra_attributes": coordinator.extra_attributes,
    }
