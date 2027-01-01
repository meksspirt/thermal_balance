"""Unit tests for ThermalBalanceCoordinator."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from mock_ha import MockConfigEntry, MockHomeAssistant, MockState, setup_mock_homeassistant

setup_mock_homeassistant()

from custom_components.thermal_balance.coordinator import ThermalBalanceCoordinator
from custom_components.thermal_balance.const import (
    BINARY_SENSOR_RECOMMEND_OPEN_WINDOW,
    CONF_AC_MAX_COOLING,
    CONF_CURTAIN_TYPE,
    CONF_ELECTRICITY_RATE,
    CONF_GLAZING_TYPE,
    CONF_HVAC_MODE,
    CONF_ROOM_AREA,
    CONF_SENSOR_AC_POWER,
    CONF_SENSOR_ILLUMINANCE,
    CONF_SENSOR_INTERNAL_POWER,
    CONF_SENSOR_RH_IN,
    CONF_SENSOR_SOLAR,
    CONF_SENSOR_T_ADJACENT,
    CONF_SENSOR_T_IN,
    CONF_SENSOR_T_OUT,
    CONF_SENSOR_WEATHER,
    CONF_SENSOR_WINDOW,
    CONF_USE_EMPIRICAL_HLC,
    GLAZING_TYPE_LOW_E_TRIPLE,
    HVAC_MODE_COOLING,
    HVAC_MODE_HEATING,
    SENSOR_DAILY_THERMAL_BALANCE,
    SENSOR_EMPIRICAL_K_FACTOR,
    SENSOR_EQUILIBRIUM_TEMPERATURE,
    SENSOR_INSTANT_HEAT_GAIN,
    SENSOR_REQUIRED_AC_POWER,
    SENSOR_TOTAL_HEAT_ABSORBED,
)


class TestThermalBalanceCoordinator(unittest.TestCase):
    """Test suite for ThermalBalanceCoordinator."""

    def setUp(self) -> None:
        """Set up test environment with mock HA and coordinator."""
        self.hass = MockHomeAssistant()
        self.entry_data = {
            CONF_ROOM_AREA: 20.0,
            CONF_AC_MAX_COOLING: 3350.0,
            CONF_ELECTRICITY_RATE: 4.32,
            CONF_SENSOR_T_IN: "sensor.indoor_temp",
            CONF_SENSOR_T_OUT: "sensor.outdoor_temp",
            CONF_SENSOR_AC_POWER: "sensor.ac_power",
            CONF_SENSOR_WEATHER: "weather.forecast",
            CONF_SENSOR_ILLUMINANCE: "sensor.room_lux",
            CONF_SENSOR_WINDOW: "binary_sensor.window_contact",
            CONF_HVAC_MODE: HVAC_MODE_COOLING,
            CONF_USE_EMPIRICAL_HLC: True,
        }
        self.entry = MockConfigEntry(data=self.entry_data)
        self.coordinator = ThermalBalanceCoordinator(self.hass, self.entry)

    def test_coordinator_init(self) -> None:
        """Test coordinator initialization geometry and parameters."""
        self.assertEqual(self.coordinator.geometry.room_area, 20.0)
        self.assertEqual(self.coordinator.ac_max_cooling, 3350.0)
        self.assertEqual(self.coordinator.electricity_rate, 4.32)
        self.assertTrue(self.coordinator.has_weather_sensor)
        self.assertFalse(self.coordinator.has_solar_sensor)

    def test_recalculate_clear_sky_solar_estimation(self) -> None:
        """Test that solar irradiance is automatically estimated when solar sensor is absent."""
        # Set sun elevation to 60 degrees (summer noon) and clear weather
        self.hass.states.set("sun.sun", "above_horizon", {"elevation": 60.0, "azimuth": 180.0})
        self.hass.states.set("weather.forecast", "sunny", {"cloud_coverage": 0})
        self.hass.states.set("sensor.indoor_temp", "24.0")
        self.hass.states.set("sensor.outdoor_temp", "32.0")
        self.hass.states.set("sensor.ac_power", "800.0")

        self.coordinator.t_in_val = 24.0
        self.coordinator.t_out_val = 32.0
        self.coordinator.ac_power_val = 800.0

        self.coordinator.recalculate()

        # Solar value should be calculated automatically (> 800 W/m²)
        self.assertGreater(self.coordinator.solar_val, 750.0)
        self.assertIn(SENSOR_INSTANT_HEAT_GAIN, self.coordinator.data)
        self.assertIn(SENSOR_EQUILIBRIUM_TEMPERATURE, self.coordinator.data)
        self.assertIn(SENSOR_REQUIRED_AC_POWER, self.coordinator.data)
        self.assertGreater(self.coordinator.data[SENSOR_EQUILIBRIUM_TEMPERATURE], 32.0)

    def test_curtain_lux_auto_detection(self) -> None:
        """Test that curtains are detected closed when room illuminance is below threshold in daylight."""
        self.hass.states.set("sun.sun", "above_horizon", {"elevation": 45.0, "azimuth": 180.0})
        self.coordinator.illuminance_val = 50.0  # Lux < threshold 150
        self.coordinator.recalculate()
        self.assertTrue(self.coordinator.curtains_closed)

        # Higher lux -> curtains open
        self.coordinator.illuminance_val = 450.0
        self.coordinator.recalculate()
        self.assertFalse(self.coordinator.curtains_closed)

    def test_midnight_reset_accumulators(self) -> None:
        """Test that midnight reset zeros out daily accumulators."""
        self.coordinator.daily_heat_absorbed = 12.5
        self.coordinator.daily_ac_thermal_energy = 10.2
        self.coordinator.daily_ac_elec_kwh = 3.5
        self.coordinator.daily_shading_heat_saved_kwh = 2.1

        now = datetime.now(timezone.utc)
        self.coordinator._async_handle_midnight_reset(now)

        self.assertEqual(self.coordinator.daily_heat_absorbed, 0.0)
        self.assertEqual(self.coordinator.daily_ac_thermal_energy, 0.0)
        self.assertEqual(self.coordinator.daily_ac_elec_kwh, 0.0)
        self.assertEqual(self.coordinator.daily_shading_heat_saved_kwh, 0.0)

    def test_interactive_coordinator_actions(self) -> None:
        """Test button/number/select interactive coordinator actions."""
        import asyncio

        # Reset daily
        self.coordinator.daily_heat_absorbed = 5.0
        asyncio.run(self.coordinator.async_reset_daily())
        self.assertEqual(self.coordinator.daily_heat_absorbed, 0.0)

        # Set electricity rate
        asyncio.run(self.coordinator.async_set_electricity_rate(5.50))
        self.assertEqual(self.coordinator.electricity_rate, 5.50)

        # Set curtain type
        asyncio.run(self.coordinator.async_set_curtain_type("blackout"))
        self.assertEqual(self.coordinator.curtain_type, "blackout")

        # Reset K-factor
        self.coordinator._k_samples_count = 50
        asyncio.run(self.coordinator.async_reset_k_factor())
        self.assertEqual(self.coordinator._k_samples_count, 0)

    def test_temperature_derivative_regression(self) -> None:
        """Test indoor temperature linear regression derivative slope."""
        now = datetime.now(timezone.utc)

        # Populate rolling temperature readings: 22.0°C -> 20.0°C over 10 minutes (-12°C/hour slope clamped)
        self.coordinator.t_in_val = 22.0
        self.coordinator._calculate_t_in_derivative(now - timedelta(minutes=10))

        self.coordinator.t_in_val = 21.0
        self.coordinator._calculate_t_in_derivative(now - timedelta(minutes=5))

        self.coordinator.t_in_val = 20.0
        slope = self.coordinator._calculate_t_in_derivative(now)

        self.assertLess(slope, 0.0)  # Cooling down

    def test_monotonic_heat_accumulation_when_cooler_outside(self) -> None:
        """Test that heat accumulator does not decrease when outdoor is colder than indoor."""
        now = datetime.now(timezone.utc)
        self.coordinator.total_heat_absorbed = 10.0
        self.coordinator.daily_heat_absorbed = 5.0
        self.coordinator.last_update_time = now - timedelta(seconds=30)

        # Outdoor is cooler than indoor, solar is 0 -> p_env is negative (heat loss)
        self.coordinator.t_in_val = 24.0
        self.coordinator.t_out_val = 15.0
        self.coordinator.solar_val = 0.0
        self.coordinator.ac_power_val = 0.0

        self.coordinator.recalculate()

        # Net environmental flux should be negative
        self.assertLess(self.coordinator.data[SENSOR_INSTANT_HEAT_GAIN], 0.0)
        # But accumulated heat absorbed must NOT decrease!
        self.assertGreaterEqual(self.coordinator.total_heat_absorbed, 10.0)
        self.assertGreaterEqual(self.coordinator.daily_heat_absorbed, 5.0)

    def test_k_factor_ema_sampling_invariance(self) -> None:
        """Test that rapid sensor update bursts do not cause runaway K-factor smoothing."""
        self.coordinator.empirical_k_val = 10.0
        self.coordinator._k_samples_count = 0
        self.coordinator.window_is_open = False
        self.coordinator.ac_power_val = 500.0
        self.coordinator.t_in_val = 24.0
        self.coordinator.t_out_val = 32.0

        # Simulate 20 rapid recalculations arriving within sub-second intervals (e.g. sensor flutter)
        for _ in range(20):
            self.coordinator.recalculate()

        # Because minimum calibration interval is 15s, samples count must not increment 20 times!
        self.assertLessEqual(self.coordinator._k_samples_count, 1)

    def test_dt_dt_history_resilience_to_sensor_flood(self) -> None:
        """Test that rapid non-temperature updates do not exhaust the 10-minute dT/dt regression window."""
        now = datetime.now(timezone.utc)

        # Record genuine temperature drop: 23°C at t-8m, 21°C at t-4m
        self.coordinator.t_in_val = 23.0
        self.coordinator._calculate_t_in_derivative(now - timedelta(minutes=8))
        self.coordinator.t_in_val = 21.0
        self.coordinator._calculate_t_in_derivative(now - timedelta(minutes=4))

        # Now simulate 100 rapid power/lux sensor updates in 5 seconds where indoor temp is unchanged (20°C)
        self.coordinator.t_in_val = 20.0
        for i in range(100):
            t_instant = now + timedelta(milliseconds=i * 50)
            self.coordinator._calculate_t_in_derivative(t_instant)

        # Buffer must NOT be cleared of historical points from 8 and 4 minutes ago
        self.assertGreaterEqual(len(self.coordinator._t_in_history), 3)
        t_span = (self.coordinator._t_in_history[-1][0] - self.coordinator._t_in_history[0][0]).total_seconds()
        self.assertGreater(t_span, 200.0)

        # Slope must still accurately reflect the cooling trend (< 0)
        slope = self.coordinator._calculate_t_in_derivative(now + timedelta(seconds=6))
        self.assertLess(slope, 0.0)

    def test_restore_state_same_day_vs_previous_day(self) -> None:
        """Test that state restoration preserves all-time accumulators and only restores daily on same day."""
        import asyncio
        from custom_components.thermal_balance.sensor import ThermalBalanceSensor, SENSOR_TYPES

        now = datetime.now(timezone.utc)
        yesterday = now - timedelta(days=1)

        total_desc = next(d for d in SENSOR_TYPES if d.key == SENSOR_TOTAL_HEAT_ABSORBED)
        daily_desc = next(d for d in SENSOR_TYPES if d.key == SENSOR_DAILY_THERMAL_BALANCE)

        # --- Test 1: Restore from same day ---
        sensor_daily = ThermalBalanceSensor(self.coordinator, self.entry, daily_desc)
        sensor_daily._mock_last_state = MockState(
            state="2.5",
            attributes={"daily_heat_absorbed": 3.0, "daily_ac_thermal_energy": 0.5},
            last_updated=now,
        )
        asyncio.run(sensor_daily.async_added_to_hass())

        self.assertEqual(self.coordinator.daily_heat_absorbed, 3.0)
        self.assertEqual(self.coordinator.daily_ac_thermal_energy, 0.5)

        # --- Test 2: Restore from previous day ---
        self.coordinator.daily_heat_absorbed = 0.0
        self.coordinator.daily_ac_thermal_energy = 0.0

        sensor_daily_old = ThermalBalanceSensor(self.coordinator, self.entry, daily_desc)
        sensor_daily_old._mock_last_state = MockState(
            state="2.5",
            attributes={"daily_heat_absorbed": 9.0, "daily_ac_thermal_energy": 7.0},
            last_updated=yesterday,
        )
        asyncio.run(sensor_daily_old.async_added_to_hass())

        # Stale daily accumulators from yesterday must NOT be restored!
        self.assertEqual(self.coordinator.daily_heat_absorbed, 0.0)
        self.assertEqual(self.coordinator.daily_ac_thermal_energy, 0.0)

        # But total heat absorbed must be restored regardless of day
        sensor_total = ThermalBalanceSensor(self.coordinator, self.entry, total_desc)
        sensor_total._mock_last_state = MockState(state="125.4", last_updated=yesterday)
        asyncio.run(sensor_total.async_added_to_hass())
        self.assertEqual(self.coordinator.total_heat_absorbed, 125.4)
        self.assertEqual(self.coordinator.data[SENSOR_TOTAL_HEAT_ABSORBED], 125.4)

    def test_restore_k_factor_samples_count_and_no_startup_poisoning(self) -> None:
        """Test K-factor samples_count restoration and unavailable-sensor guard on startup."""
        import asyncio
        from unittest.mock import MagicMock
        from custom_components.thermal_balance.sensor import ThermalBalanceSensor, SENSOR_TYPES

        k_desc = next(d for d in SENSOR_TYPES if d.key == SENSOR_EMPIRICAL_K_FACTOR)
        sensor_k = ThermalBalanceSensor(self.coordinator, self.entry, k_desc)

        # Simulate HA boot when mandatory sensors are not yet available
        self.coordinator._unavailable_mandatory_sensors = {"sensor.indoor_temp"}
        sensor_k._mock_last_state = MockState(
            state="8.78",
            attributes={"samples_count": 12},
            last_updated=datetime.now(timezone.utc),
        )
        asyncio.run(sensor_k.async_added_to_hass())

        self.assertEqual(self.coordinator.empirical_k_val, 8.78)
        self.assertEqual(self.coordinator._k_samples_count, 12)
        self.assertEqual(self.coordinator.hlc_closed, 8.78)
        # History tracker must remain empty while mandatory sensor is unavailable (no 20.0°C poisoning!)
        self.assertEqual(len(self.coordinator._t_in_history), 0)

        # Also calling recalculate() directly while mandatory sensors are unavailable must be a no-op for history
        self.coordinator.recalculate()
        self.assertEqual(len(self.coordinator._t_in_history), 0)
        self.assertFalse(self.coordinator.last_update_success)

        # Simulate sensor recovery to 18.4°C -> no artificial -10°C/h spike
        ev_t_in = MagicMock()
        ev_t_in.data = {"entity_id": "sensor.indoor_temp", "new_state": MockState("18.4")}
        self.coordinator._async_handle_state_change(ev_t_in)
        self.assertTrue(self.coordinator.last_update_success)
        self.assertEqual(len(self.coordinator._t_in_history), 1)
        self.assertEqual(self.coordinator.dt_dt_c_per_h, 0.0)

    def test_store_roundtrip_climate_target_and_deadband_publishing(self) -> None:
        """Test Store persistence, climate target reading, and publish deadband on jitter."""
        import asyncio

        # Climate thermostat setpoint overrides default 23.0°C (so required power is strictly lower for 20°C)
        self.coordinator.hvac_mode = HVAC_MODE_HEATING
        self.coordinator.t_in_val = 19.5
        self.coordinator.t_out_val = 2.0
        self.coordinator.sensor_climate = ""
        self.coordinator.recalculate()
        req_default_23 = self.coordinator.data[SENSOR_REQUIRED_AC_POWER]

        self.hass.states.set("climate.room_ac", "heat", {"temperature": 20.0, "hvac_action": "heating"})
        self.coordinator.sensor_climate = "climate.room_ac"
        self.coordinator.recalculate()
        self.assertLess(self.coordinator.data[SENSOR_REQUIRED_AC_POWER], req_default_23)

        # Save state to Store and reload into a fresh coordinator
        self.coordinator.total_heat_lost = 4.25
        self.coordinator.daily_heat_lost = 1.15
        self.coordinator.total_ac_heating_energy = 8.5
        self.coordinator.daily_ac_heating_energy = 2.3
        self.coordinator._k_samples_count = 14
        self.coordinator.empirical_k_val = 7.8
        asyncio.run(self.coordinator.async_save_storage())

        coord2 = ThermalBalanceCoordinator(self.hass, self.entry)
        coord2._store = self.coordinator._store
        asyncio.run(coord2.async_load_storage())
        self.assertTrue(coord2._storage_loaded)
        self.assertEqual(coord2.total_heat_lost, 4.25)
        self.assertEqual(coord2.daily_heat_lost, 1.15)
        self.assertEqual(coord2.total_ac_heating_energy, 8.5)
        self.assertEqual(coord2.daily_ac_heating_energy, 2.3)
        self.assertEqual(coord2._k_samples_count, 14)
        self.assertEqual(coord2.hlc_closed, 7.8)

        # Deadband: 0.01°C jitter should NOT fire listener notifications after initial publish
        calls = []
        coord2.async_add_listener(lambda: calls.append(1))
        coord2.t_in_val = 20.00
        coord2.t_out_val = 5.00
        coord2.recalculate()
        self.assertEqual(len(calls), 1)

        coord2.t_in_val = 20.01
        coord2.recalculate()
        self.assertEqual(len(calls), 1)  # Suppressed by deadband!

        coord2.t_in_val = 21.00
        coord2.recalculate()
        self.assertEqual(len(calls), 2)  # Significant change publishes!

    def test_store_persists_ukf_state(self) -> None:
        """Test HA Store roundtrip persists and restores UKF T_mass and Q_dist."""
        import asyncio

        self.coordinator.engine.ukf.restore(21.5, 22.8, 7.5, 180.0)
        asyncio.run(self.coordinator.async_save_storage())

        coord2 = ThermalBalanceCoordinator(self.hass, self.entry)
        coord2._store = self.coordinator._store
        asyncio.run(coord2.async_load_storage())
        self.assertAlmostEqual(coord2.engine.ukf.t_mass_c, 22.8, places=2)
        self.assertAlmostEqual(coord2.engine.ukf.k_est_w_k, 7.5, places=2)
        self.assertAlmostEqual(coord2.engine.ukf.q_disturbance_w, 180.0, places=1)
        self.assertTrue(coord2.engine._ukf_initialized)

    def test_weather_fallbacks_elevation_and_glazing_type(self) -> None:
        """Test weather.* fallback for RH/wind/bearing, elevation propagation, and glazing_type."""
        self.hass.config.elevation = 1500.0
        entry = MockConfigEntry(
            data={
                **self.entry_data,
                CONF_SENSOR_RH_IN: "sensor.rh_in",
                CONF_GLAZING_TYPE: GLAZING_TYPE_LOW_E_TRIPLE,
            }
        )
        coord = ThermalBalanceCoordinator(self.hass, entry)
        self.assertEqual(coord.elevation_m, 1500.0)
        self.assertEqual(coord.glazing_type, GLAZING_TYPE_LOW_E_TRIPLE)

        # Weather entity provides humidity, wind_speed, wind_bearing (no dedicated sensors configured)
        self.hass.states.set(
            "weather.forecast",
            "cloudy",
            {
                "cloud_coverage": 80,
                "humidity": 90,
                "wind_speed": 18.0,
                "wind_speed_unit": "km/h",
                "wind_bearing": "S",
            },
        )
        coord.t_in_val = 24.0
        coord.rh_in_val = 45.0
        coord.t_out_val = 22.0
        coord.window_is_open = True
        coord.recalculate()

        heat_attrs = coord.extra_attributes[SENSOR_INSTANT_HEAT_GAIN]
        self.assertEqual(heat_attrs["glazing_type"], GLAZING_TYPE_LOW_E_TRIPLE)
        self.assertEqual(heat_attrs["elevation_m"], 1500.0)
        self.assertAlmostEqual(heat_attrs["air_density_kg_m3"], 0.99, delta=0.05)
        self.assertEqual(heat_attrs["wind_speed_ms"], 5.0)
        self.assertEqual(heat_attrs["wind_dir_deg"], 180.0)

        win_attrs = coord.extra_attributes[BINARY_SENSOR_RECOMMEND_OPEN_WINDOW]
        self.assertTrue(win_attrs["enthalpy_economizer_active"])
        self.assertIsNotNone(win_attrs["enthalpy_out_kj_kg"])

    def test_internal_power_and_adjacent_temperature_sensors(self) -> None:
        """Test dynamic internal power sensor (kW->W conversion) and adjacent room temperature sensor."""
        from unittest.mock import MagicMock

        entry = MockConfigEntry(
            data={
                **self.entry_data,
                CONF_SENSOR_INTERNAL_POWER: "sensor.room_plug_power",
                CONF_SENSOR_T_ADJACENT: "sensor.hallway_temp",
            }
        )
        coord = ThermalBalanceCoordinator(self.hass, entry)
        self.assertTrue(coord.has_internal_power_sensor)
        self.assertTrue(coord.has_t_adjacent_sensor)

        self.hass.states.set("sensor.indoor_temp", "22.0")
        self.hass.states.set("sensor.outdoor_temp", "22.0")
        self.hass.states.set("sensor.ac_power", "0.0")
        self.hass.states.set("sensor.room_plug_power", "0.25", {"unit_of_measurement": "kW"})
        self.hass.states.set("sensor.hallway_temp", "17.0")
        coord._read_initial_states()
        coord.recalculate()

        heat_attrs = coord.extra_attributes[SENSOR_INSTANT_HEAT_GAIN]
        self.assertAlmostEqual(heat_attrs["p_internal_sensor_w"], 250.0, delta=0.1)
        self.assertEqual(heat_attrs["t_adjacent_c"], 17.0)
        self.assertLess(heat_attrs["p_adjacent_w"], 0.0)

        # Live state update to adjacent temp above indoor flips flux positive
        ev_adj = MagicMock()
        ev_adj.data = {"entity_id": "sensor.hallway_temp", "new_state": MockState("25.0")}
        coord._async_handle_state_change(ev_adj)
        heat_attrs_after = coord.extra_attributes[SENSOR_INSTANT_HEAT_GAIN]
        self.assertEqual(heat_attrs_after["t_adjacent_c"], 25.0)
        self.assertGreater(heat_attrs_after["p_adjacent_w"], 0.0)


if __name__ == "__main__":
    unittest.main()
