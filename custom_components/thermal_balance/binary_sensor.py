"""Binary sensor platform for Thermal Balance custom component."""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Final

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    BINARY_SENSOR_CONDENSATION_MOLD_RISK,
    BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY,
    BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS,
    BINARY_SENSOR_RECOMMEND_OPEN_WINDOW,
    BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT,
    DOMAIN,
    SENSOR_AC_CARNOT_COP,
    SENSOR_INSTANT_HEAT_GAIN,
    SENSOR_REQUIRED_AC_POWER,
)
from .coordinator import ThermalBalanceCoordinator
from .model import CURTAIN_TYPE_FACTORS

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES: Final = 0


@dataclass(frozen=True)
class ThermalBalanceBinarySensorDescription(BinarySensorEntityDescription):
    """Class describing Thermal Balance binary sensor entities."""


BINARY_SENSOR_TYPES: tuple[ThermalBalanceBinarySensorDescription, ...] = (
    ThermalBalanceBinarySensorDescription(
        key=BINARY_SENSOR_RECOMMEND_OPEN_WINDOW,
        translation_key=BINARY_SENSOR_RECOMMEND_OPEN_WINDOW,
    ),
    ThermalBalanceBinarySensorDescription(
        key=BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS,
        translation_key=BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS,
    ),
    ThermalBalanceBinarySensorDescription(
        key=BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY,
        translation_key=BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY,
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
    ThermalBalanceBinarySensorDescription(
        key=BINARY_SENSOR_CONDENSATION_MOLD_RISK,
        translation_key=BINARY_SENSOR_CONDENSATION_MOLD_RISK,
        device_class=BinarySensorDeviceClass.MOISTURE,
    ),
    ThermalBalanceBinarySensorDescription(
        key=BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT,
        translation_key=BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Thermal Balance binary sensors from a config entry."""
    coordinator: ThermalBalanceCoordinator = entry.runtime_data

    async_add_entities(
        ThermalBalanceBinarySensor(coordinator, description, entry)
        for description in BINARY_SENSOR_TYPES
    )


class ThermalBalanceBinarySensor(CoordinatorEntity[ThermalBalanceCoordinator], BinarySensorEntity):
    """Representation of a Thermal Balance binary sensor."""

    entity_description: ThermalBalanceBinarySensorDescription

    def __init__(
        self,
        coordinator: ThermalBalanceCoordinator,
        description: ThermalBalanceBinarySensorDescription,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator)
        self.entry = entry
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_has_entity_name = True
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Thermal Balance",
            model="Thermodynamics Hub",
        )

    @property
    def is_on(self) -> bool:
        """Return true if the binary sensor is on."""
        return bool(self.coordinator.data.get(self.entity_description.key, False))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes for advice and financial impact."""
        key = self.entity_description.key
        attrs: dict[str, Any] = {}
        if key == BINARY_SENSOR_RECOMMEND_OPEN_WINDOW:
            t_in = self.coordinator.t_in_val
            t_out = self.coordinator.t_out_val
            win_attrs = self.coordinator.extra_attributes.get(BINARY_SENSOR_RECOMMEND_OPEN_WINDOW, {})
            h_in = win_attrs.get("enthalpy_in_kj_kg")
            h_out = win_attrs.get("enthalpy_out_kj_kg")
            dp_out = win_attrs.get("dew_point_out_c")
            enthalpy_active = bool(win_attrs.get("enthalpy_economizer_active"))
            blocked_humidity = bool(win_attrs.get("blocked_by_humidity"))

            if self.is_on:
                if enthalpy_active and h_in is not None and h_out is not None:
                    attrs["advice"] = (
                        f"Outdoor air ({t_out:.1f}°C, enthalpy {h_out:.1f} kJ/kg) is cooler and drier "
                        f"than indoor ({t_in:.1f}°C, {h_in:.1f} kJ/kg). Open window for free cooling!"
                    )
                else:
                    attrs["advice"] = f"Outdoor air ({t_out:.1f}°C) is cooler than indoor ({t_in:.1f}°C). Open window for free cooling!"
            elif self.coordinator.window_is_open:
                attrs["advice"] = "Window is already open."
            elif self.coordinator.is_heating:
                attrs["advice"] = "Heating mode is active; keep window closed to retain indoor warmth."
            elif t_in < 22.0:
                attrs["advice"] = f"Indoor temperature ({t_in:.1f}°C) is already comfortable; free cooling not needed."
            elif blocked_humidity and h_in is not None and h_out is not None:
                dp_text = f", dew point {dp_out:.1f}°C" if dp_out is not None else ""
                attrs["advice"] = (
                    f"Outdoor air is cooler ({t_out:.1f}°C) but too humid "
                    f"(enthalpy {h_out:.1f} vs {h_in:.1f} kJ/kg{dp_text}). Keep window closed."
                )
            else:
                attrs["advice"] = f"Outdoor air ({t_out:.1f}°C) is not sufficiently cooler than indoor ({t_in:.1f}°C). Keep window closed."
            attrs["temp_difference_c"] = round(t_in - t_out, 1)
            attrs["enthalpy_in_kj_kg"] = h_in
            attrs["enthalpy_out_kj_kg"] = h_out
            attrs["dew_point_in_c"] = win_attrs.get("dew_point_in_c")
            attrs["dew_point_out_c"] = dp_out
            attrs["enthalpy_economizer_active"] = enthalpy_active
            attrs["blocked_by_humidity"] = blocked_humidity

        elif key == BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS:
            solar = self.coordinator.solar_val
            rate = self.coordinator.electricity_rate
            symbol = self.coordinator.currency_symbol

            curtain_factors = CURTAIN_TYPE_FACTORS.get(
                self.coordinator.curtain_type, CURTAIN_TYPE_FACTORS["roller_gaps"]
            )
            saved_fraction = curtain_factors[1]

            # Use AOI-calculated incident solar radiation on window
            heat_gain_attrs = self.coordinator.extra_attributes.get(SENSOR_INSTANT_HEAT_GAIN, {})
            p_solar_incident = heat_gain_attrs.get("p_solar_incident_w")
            if p_solar_incident is not None:
                incident_solar_w = float(p_solar_incident)
            else:
                p_solar_current = heat_gain_attrs.get("p_solar_w", 0.0)
                g_current = heat_gain_attrs.get("g_solar_factor", 0.70)
                incident_solar_w = p_solar_current / g_current if g_current > 0 else 0.0
            pot_w = incident_solar_w * saved_fraction

            cop_raw = self.coordinator.data.get(SENSOR_AC_CARNOT_COP, 3.2)
            cop = cop_raw if cop_raw and cop_raw > 0 else 3.2
            saved_kwh_day = (pot_w / cop / 1000.0) * 12.0
            saved_cost_day = saved_kwh_day * rate

            curt_extra = self.coordinator.extra_attributes.get(BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS, {})
            rad_overheat = bool(curt_extra.get("radiative_overheating"))
            t_win_surf = curt_extra.get("t_window_surface_c")
            if self.is_on and rad_overheat and t_win_surf is not None:
                attrs["advice"] = (
                    f"Radiative overheating from sun-heated glazing ({t_win_surf:.1f} C). "
                    "Close curtains to reduce mean radiant temperature and improve comfort!"
                )
            elif self.is_on:
                attrs["advice"] = f"High solar radiation ({solar:.0f} W/m²). Close curtains to reduce solar heat gain!"
            else:
                attrs["advice"] = "Solar radiation is low or curtains are already closed."
            attrs["solar_radiation_w_m2"] = round(solar, 1)
            attrs["potential_heat_reduction_w"] = round(pot_w, 0)
            attrs["potential_daily_savings"] = f"{saved_cost_day:.2f} {symbol}/day"
            attrs.update(curt_extra)

        elif key == BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY:
            is_heating = self.coordinator.is_heating
            ac_max = self.coordinator.ac_max_cooling * (1.20 if is_heating else 1.0)
            req_power = self.coordinator.data.get(SENSOR_REQUIRED_AC_POWER, 0.0)
            if self.is_on:
                attrs["advice"] = (
                    f"Room thermal load ({req_power:.0f} W) exceeds rated equipment capacity ({ac_max:.0f} W). "
                    "Close curtains or reduce ventilation to maintain comfort."
                )
            else:
                attrs["advice"] = f"Equipment capacity ({ac_max:.0f} W) is sufficient for current thermal load."
            attrs["rated_capacity_w"] = round(ac_max, 0)
            attrs["required_power_w"] = round(req_power, 0)

        elif key == BINARY_SENSOR_CONDENSATION_MOLD_RISK:
            cm_attrs = self.coordinator.extra_attributes.get(BINARY_SENSOR_CONDENSATION_MOLD_RISK, {})
            has_rh_in = bool(cm_attrs.get("has_rh_in_sensor"))
            t_si = cm_attrs.get("window_surface_temp_c")
            dp_in = cm_attrs.get("indoor_dew_point_c")
            rh_si = cm_attrs.get("surface_rh_pct")
            cond_risk = bool(cm_attrs.get("condensation_risk"))
            mold_risk = bool(cm_attrs.get("mold_risk"))

            if not has_rh_in:
                attrs["advice"] = "Indoor humidity sensor is not configured; condensation and mold risk evaluation is disabled."
            elif cond_risk and t_si is not None and dp_in is not None:
                attrs["advice"] = (
                    f"Condensation risk! Inner window surface ({t_si:.1f}°C) is at or below indoor dew point ({dp_in:.1f}°C). "
                    "Lower indoor humidity or briefly ventilate."
                )
            elif mold_risk and t_si is not None and rh_si is not None:
                attrs["advice"] = (
                    f"Mold growth risk (ISO 13788): estimated surface humidity is {rh_si:.0f}% at {t_si:.1f}°C (>= 80% threshold)."
                )
            elif t_si is not None and rh_si is not None:
                attrs["advice"] = f"Window surface is safe ({t_si:.1f}°C, {rh_si:.0f}% surface RH)."
            else:
                attrs["advice"] = "Window surface is safe."

            attrs.update(cm_attrs)

        elif key == BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT:
            prbc_attrs = self.coordinator.extra_attributes.get(BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT, {})
            mode = prbc_attrs.get("mode", "idle")
            offset = prbc_attrs.get("recommended_setpoint_offset_c", 0.0)
            target = prbc_attrs.get("recommended_target_temp_c")
            reason = prbc_attrs.get("reason", "")
            if self.is_on and mode == "preheat":
                attrs["advice"] = (
                    f"Pre-heat recommended: shift setpoint by +{abs(offset):.1f} C "
                    f"(to {target:.1f} C). {reason}"
                )
            elif self.is_on and mode == "precool":
                attrs["advice"] = (
                    f"Pre-cool recommended: shift setpoint by -{abs(offset):.1f} C "
                    f"(to {target:.1f} C). {reason}"
                )
            else:
                attrs["advice"] = reason or "No pre-cooling or pre-heating shift recommended right now."
            attrs.update(prbc_attrs)

        return attrs
