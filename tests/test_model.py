"""Unit tests for pure Python thermodynamic model of Thermal Balance."""
import os
import sys
import unittest

# Allow importing model directly without triggering custom_components/__init__.py
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "custom_components", "thermal_balance")))

from model import (
    CURTAIN_OPTICAL_SPECS,
    CURTAIN_TYPE_FACTORS,
    GLAZING_SPECS,
    RoomGeometry,
    ThermalUKF,
    ThermodynamicInputs,
    calculate_ac_performance,
    calculate_air_density,
    calculate_angular_shgc_ratio,
    calculate_atmospheric_pressure_kpa,
    calculate_closed_infiltration_ach,
    calculate_coil_adp_shr,
    calculate_condensation_mold_risk,
    calculate_curtain_optical_factors,
    calculate_dew_point,
    calculate_dynamic_k_factor,
    calculate_enthalpy,
    calculate_equilibrium_temperature,
    calculate_humidity_ratio,
    calculate_integral_k_factor,
    calculate_inverter_plr_factor,
    calculate_open_window_ach,
    calculate_required_hvac_power,
    calculate_sky_lwr_cooling,
    calculate_solar_radiation,
    calculate_staffell_heating_cop,
    calculate_thermal_balance,
    calculate_thermal_comfort,
    estimate_solar_irradiance,
    evaluate_prbc_precool_preheat,
)


class TestThermodynamicModel(unittest.TestCase):
    """Test suite for thermodynamic model functions and classes."""

    def setUp(self) -> None:
        """Set up standard room geometry for testing."""
        self.geometry = RoomGeometry(
            room_area=20.0,
            ceiling_height=2.7,
            window_area=3.0,
            external_walls_fraction=0.25,
            u_wall=0.3,
            u_window=1.1,
        )

    def test_dew_point_calculation(self) -> None:
        """Test Magnus-Tetens dew point formula accuracy."""
        dp = calculate_dew_point(25.0, 50.0)
        self.assertAlmostEqual(dp, 13.9, delta=0.3)

        dp_100 = calculate_dew_point(20.0, 100.0)
        self.assertAlmostEqual(dp_100, 20.0, delta=0.1)

        dp_zero = calculate_dew_point(20.0, 0.0)
        self.assertEqual(dp_zero, 20.0)

    def test_humidity_ratio_and_enthalpy(self) -> None:
        """Test humidity ratio and moist air specific enthalpy calculations."""
        w = calculate_humidity_ratio(25.0, 50.0)
        self.assertGreater(w, 0.009)
        self.assertLess(w, 0.011)

        h = calculate_enthalpy(25.0, 50.0)
        self.assertAlmostEqual(h, 50.5, delta=1.5)

    def test_room_geometry_properties(self) -> None:
        """Test room capacity and theoretical HLC calculation."""
        self.assertAlmostEqual(self.geometry.volume, 54.0, delta=0.01)
        self.assertAlmostEqual(self.geometry.c_air, 18.144, delta=0.01)
        self.assertAlmostEqual(self.geometry.c_mass, 800.0, delta=0.01)
        self.assertAlmostEqual(self.geometry.c_total, 818.144, delta=0.01)

        self.assertGreater(self.geometry.hlc_theoretical, 0.0)
        self.assertLess(self.geometry.hlc_theoretical, 20.0)

    def test_ac_performance_when_off(self) -> None:
        """Test AC performance when electrical power is below 20W threshold."""
        inputs = ThermodynamicInputs(
            t_in=25.0,
            t_out=32.0,
            solar_irradiance=500.0,
            ac_power=10.0,
        )
        perf = calculate_ac_performance(inputs, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)

        self.assertEqual(perf.p_cooling, 0.0)
        self.assertEqual(perf.p_cooling_sensible, 0.0)
        self.assertEqual(perf.cop, 0.0)
        self.assertEqual(perf.condensation_rate_lh, 0.0)
        self.assertEqual(perf.t_ac_exit, 25.0)

    def test_ac_performance_when_running_model(self) -> None:
        """Test AC performance in theoretical COP mode (no louver exit sensor)."""
        inputs = ThermodynamicInputs(
            t_in=24.0,
            t_out=32.0,
            solar_irradiance=400.0,
            ac_power=600.0,
            rh_in=50.0,
            has_rh_in=True,
        )
        perf = calculate_ac_performance(inputs, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)

        self.assertGreater(perf.p_cooling, 1500.0)
        self.assertGreater(perf.cop, 2.5)
        self.assertLess(perf.cop, 5.5)
        self.assertGreater(perf.p_cooling_sensible, 0.0)
        self.assertGreater(perf.p_cooling_latent, 0.0)
        self.assertLess(perf.t_ac_exit, 24.0)

    def test_ac_performance_with_measured_louver_sensor(self) -> None:
        """Test AC performance when physical outlet temperature sensor is available."""
        inputs = ThermodynamicInputs(
            t_in=25.0,
            t_out=33.0,
            solar_irradiance=600.0,
            ac_power=750.0,
            t_ac_exit=12.0,
            has_t_ac_exit=True,
            rh_in=55.0,
            has_rh_in=True,
        )
        perf = calculate_ac_performance(inputs, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)

        self.assertEqual(perf.t_ac_exit, 12.0)
        self.assertEqual(perf.delta_t_ac, 13.0)
        self.assertGreater(perf.p_cooling, 1000.0)

    def test_thermal_balance_heating_scenario(self) -> None:
        """Test thermal balance under hot sunny conditions with AC off."""
        inputs = ThermodynamicInputs(
            t_in=22.0,
            t_out=32.0,
            solar_irradiance=600.0,
            ac_power=0.0,
            window_is_open=False,
            curtains_closed=False,
        )
        result = calculate_thermal_balance(self.geometry, inputs, 3350.0, 370.0)

        self.assertGreater(result.p_gain, 1000.0)
        self.assertEqual(result.direction, "heating")
        self.assertGreater(result.time_to_1deg_min, 0.0)
        self.assertGreater(result.p_net, 0.0)

    def test_thermal_balance_cooling_scenario(self) -> None:
        """Test thermal balance when AC cooling exceeds heat gain."""
        inputs = ThermodynamicInputs(
            t_in=25.0,
            t_out=28.0,
            solar_irradiance=100.0,
            ac_power=800.0,
            window_is_open=False,
            curtains_closed=True,
            curtain_type="blackout",
        )
        result = calculate_thermal_balance(self.geometry, inputs, 3350.0, 370.0)

        self.assertLess(result.p_net, 0.0)
        self.assertEqual(result.direction, "cooling")
        self.assertGreater(result.time_to_1deg_min, 0.0)

    def test_thermal_balance_negative_heat_loss(self) -> None:
        """Test negative heat flux (heat loss) when outdoor is cooler and window is open."""
        inputs = ThermodynamicInputs(
            t_in=24.0,
            t_out=18.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            window_is_open=True,
        )
        result = calculate_thermal_balance(self.geometry, inputs, 3350.0, 370.0)

        # In cold weather with window open, p_gain / p_env must be negative (heat loss)
        self.assertLess(result.p_gain, 0.0)
        self.assertLess(result.p_env, 0.0)
        self.assertLess(result.p_net, 0.0)
        self.assertEqual(result.direction, "cooling")

    def test_curtain_shading_effect(self) -> None:
        """Test ISO 15099 curtain optical ordering and transmitted vs secondary inward split."""
        def _calc(closed: bool, ctype: str = "blackout", wind: float = 0.0) -> object:
            inp = ThermodynamicInputs(
                t_in=24.0,
                t_out=30.0,
                solar_irradiance=700.0,
                ac_power=0.0,
                curtains_closed=closed,
                curtain_type=ctype,
                has_wind_speed=wind > 0.0,
                wind_speed_ms=wind,
            )
            return calculate_thermal_balance(self.geometry, inp, 3350.0, 370.0)

        res_open = _calc(False)
        res_ext = _calc(True, "external")
        res_ext_wind = _calc(True, "external", wind=6.0)
        res_light = _calc(True, "blackout_light")
        res_roller = _calc(True, "roller_gaps")
        res_dark = _calc(True, "blackout")

        # ISO 15099 ordering: external < reflective blackout < roller_gaps < dark blackout < open
        self.assertLess(res_ext.p_solar, res_light.p_solar)
        self.assertLess(res_light.p_solar, res_roller.p_solar)
        self.assertLess(res_roller.p_solar, res_dark.p_solar)
        self.assertLess(res_dark.p_solar, res_open.p_solar)

        # Dark indoor blackout still admits ~39-45% via secondary inward convection/radiation (N_i)
        self.assertGreater(res_dark.p_solar / res_open.p_solar, 0.55)
        self.assertLess(res_dark.p_solar / res_open.p_solar, 0.70)
        self.assertGreater(res_dark.p_solar_secondary_inward, res_dark.p_solar_transmitted)

        # External shutter secondary inward heat decreases with wind speed
        self.assertLess(res_ext_wind.p_solar, res_ext.p_solar)
        self.assertIn("blackout_light", CURTAIN_OPTICAL_SPECS)

    def test_wind_driven_ventilation(self) -> None:
        """Test increased infiltration when window is open with wind blowing into the window."""
        inputs_no_wind = ThermodynamicInputs(
            t_in=22.0,
            t_out=28.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            window_is_open=True,
            has_wind_speed=False,
        )
        res_no_wind = calculate_thermal_balance(self.geometry, inputs_no_wind, 3350.0, 370.0)

        inputs_wind = ThermodynamicInputs(
            t_in=22.0,
            t_out=28.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            window_is_open=True,
            has_wind_speed=True,
            wind_speed_ms=4.0,
            wind_dir_deg=180.0,
            window_azimuth=180.0,
        )
        res_wind = calculate_thermal_balance(self.geometry, inputs_wind, 3350.0, 370.0)

        self.assertGreater(res_wind.ventilation_ach, res_no_wind.ventilation_ach)
        self.assertGreater(res_wind.hlc_vent, res_no_wind.hlc_vent)

    def test_solar_radiation_south_facing_noon(self) -> None:
        """Test direct sun entering a South-facing window at solar noon."""
        # Window faces South (180°), Sun at South (180°), Elevation 60°
        p_total, p_dir, p_diff, aoi_deg, cos_aoi, is_direct = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=800.0,
            curtain_g_factor=0.70,
            window_azimuth=180.0,
            sun_elevation_deg=60.0,
            sun_azimuth_deg=180.0,
            has_sun_position=True,
        )

        self.assertTrue(is_direct)
        self.assertAlmostEqual(cos_aoi, 0.50, delta=0.01)
        self.assertAlmostEqual(aoi_deg, 60.0, delta=0.5)
        self.assertGreater(p_dir, 0.0)
        self.assertGreater(p_diff, 0.0)
        self.assertAlmostEqual(p_total, p_dir + p_diff, delta=0.01)
        self.assertGreater(p_dir, p_diff)

    def test_solar_radiation_north_facing_noon(self) -> None:
        """Test that a North-facing window receives only diffuse radiation at solar noon."""
        # Window faces North (0°), Sun at South (180°), Elevation 60°
        p_total, p_dir, p_diff, aoi_deg, cos_aoi, is_direct = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=800.0,
            curtain_g_factor=0.70,
            window_azimuth=0.0,
            sun_elevation_deg=60.0,
            sun_azimuth_deg=180.0,
            has_sun_position=True,
        )

        self.assertFalse(is_direct)
        self.assertLess(cos_aoi, 0.0)
        self.assertEqual(p_dir, 0.0)
        self.assertGreater(p_diff, 0.0)
        self.assertEqual(p_total, p_diff)

    def test_solar_radiation_east_vs_west_morning(self) -> None:
        """Test morning sun on East vs West facing windows."""
        # Morning: Sun at East (90°), elevation 30°
        # East window (90°)
        _, p_dir_east, _, _, _, is_direct_east = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=600.0,
            curtain_g_factor=0.70,
            window_azimuth=90.0,
            sun_elevation_deg=30.0,
            sun_azimuth_deg=90.0,
            has_sun_position=True,
        )

        # West window (270°)
        _, p_dir_west, _, _, _, is_direct_west = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=600.0,
            curtain_g_factor=0.70,
            window_azimuth=270.0,
            sun_elevation_deg=30.0,
            sun_azimuth_deg=90.0,
            has_sun_position=True,
        )

        self.assertTrue(is_direct_east)
        self.assertGreater(p_dir_east, 500.0)

        self.assertFalse(is_direct_west)
        self.assertEqual(p_dir_west, 0.0)

    def test_solar_radiation_night_and_zero_irradiance(self) -> None:
        """Test solar radiation is zero at night or zero irradiance."""
        # Sun below horizon (-10°)
        p_total, p_dir, p_diff, aoi_deg, cos_aoi, is_direct = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=0.0,
            curtain_g_factor=0.70,
            window_azimuth=180.0,
            sun_elevation_deg=-10.0,
            sun_azimuth_deg=0.0,
            has_sun_position=True,
        )
        self.assertEqual(p_total, 0.0)
        self.assertEqual(p_dir, 0.0)
        self.assertEqual(p_diff, 0.0)
        self.assertFalse(is_direct)

    def test_solar_radiation_fallback_without_sun_position(self) -> None:
        """Test fallback calculation when sun position is not provided."""
        p_total, p_dir, p_diff, aoi_deg, cos_aoi, is_direct = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=500.0,
            curtain_g_factor=0.70,
            window_azimuth=180.0,
            sun_elevation_deg=0.0,
            sun_azimuth_deg=180.0,
            has_sun_position=False,
        )
        self.assertAlmostEqual(p_total, 3.0 * 500.0 * 0.70, delta=0.01)
        self.assertAlmostEqual(p_dir, p_total * 0.8, delta=0.01)
        self.assertAlmostEqual(p_diff, p_total * 0.2, delta=0.01)

    def test_ac_performance_heating_mode(self) -> None:
        """Test AC performance in heat pump heating mode."""
        inputs = ThermodynamicInputs(
            t_in=20.0,
            t_out=2.0,
            solar_irradiance=0.0,
            ac_power=800.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf = calculate_ac_performance(inputs, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)

        self.assertTrue(perf.is_heating)
        self.assertEqual(perf.p_cooling, 0.0)
        self.assertEqual(perf.p_cooling_latent, 0.0)
        self.assertEqual(perf.condensation_rate_lh, 0.0)
        self.assertEqual(perf.shr, 1.0)
        self.assertGreater(perf.p_heating, 1500.0)
        self.assertGreater(perf.cop, 2.0)
        self.assertGreater(perf.t_ac_exit, inputs.t_in)

    def test_ac_performance_heating_standby(self) -> None:
        """Test heating mode when AC is in standby / off (power < 20W)."""
        inputs = ThermodynamicInputs(
            t_in=20.0,
            t_out=0.0,
            solar_irradiance=0.0,
            ac_power=5.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf = calculate_ac_performance(inputs, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)

        self.assertTrue(perf.is_heating)
        self.assertEqual(perf.p_heating, 0.0)
        self.assertEqual(perf.p_cooling, 0.0)
        self.assertEqual(perf.cop, 0.0)
        self.assertEqual(perf.t_ac_exit, inputs.t_in)

    def test_thermal_balance_winter_heating(self) -> None:
        """Test winter sub-zero scenario with walls losing heat and AC heating."""
        inputs = ThermodynamicInputs(
            t_in=21.0,
            t_out=-5.0,
            solar_irradiance=0.0,
            ac_power=900.0,
            is_heating=True,
            hvac_mode="heating",
        )
        result = calculate_thermal_balance(
            self.geometry,
            inputs,
            ac_max_cooling=3500.0,
            ac_airflow_m3h=370.0,
        )

        self.assertTrue(result.is_heating)
        self.assertEqual(result.hvac_mode, "heating")
        self.assertLess(result.p_wall, 0.0)  # Walls losing heat in winter
        self.assertGreater(result.p_heating, 2000.0)  # Heat pump supplying heat
        self.assertEqual(result.p_cooling, 0.0)
        # Net balance is positive (room heating up)
        self.assertGreater(result.p_net, 0.0)
        self.assertEqual(result.direction, "heating")
        self.assertGreater(result.time_to_1deg_min, 0.0)

    def test_dynamic_k_factor_steady_state(self) -> None:
        """Test dynamic K-factor calculation under steady state conditions (dT/dt = 0)."""
        # T_in = 24°C, T_out = 34°C, Delta T = 10K, HLC_theor = 15.3 W/K
        # Real wall transmission = 153 W, Solar = 100 W, AC sensible = 253 W
        k_instant, p_storage, p_wall_dyn = calculate_dynamic_k_factor(
            t_in=24.0,
            t_out=34.0,
            p_hvac=253.0,
            p_solar=100.0,
            c_total=800.0,
            dt_dt_c_per_h=0.0,
            hlc_theoretical=15.3,
            is_heating=False,
        )
        self.assertIsNotNone(k_instant)
        self.assertEqual(p_storage, 0.0)
        self.assertAlmostEqual(p_wall_dyn, 153.0, delta=0.1)
        self.assertAlmostEqual(k_instant, 15.3, delta=0.1)

    def test_dynamic_k_factor_rapid_cooling_pulldown(self) -> None:
        """Test that rapid pulldown cooldown discharges thermal mass without inflating K-factor."""
        # T_in = 24°C, T_out = 34°C, Delta T = 10K, true HLC = 15.3 W/K (wall flux = 153 W)
        # AC is running hard: sensible cooling = 1753 W, solar = 0 W
        # Room cooling at rate dT/dt = -2.0 °C/h, mass discharge = 800 * (-2.0) = -1600 W
        # Old formula without dT/dt: K_old = 1753 / 10 = 175.3 W/K (overestimated 11x!)
        # Dynamic formula: P_wall = 1753 - 1600 = 153 W -> K = 15.3 W/K (Exact!)
        k_instant, p_storage, p_wall_dyn = calculate_dynamic_k_factor(
            t_in=24.0,
            t_out=34.0,
            p_hvac=1753.0,
            p_solar=0.0,
            c_total=800.0,
            dt_dt_c_per_h=-2.0,
            hlc_theoretical=15.3,
            is_heating=False,
        )
        self.assertIsNotNone(k_instant)
        self.assertAlmostEqual(p_storage, -1600.0, delta=0.1)
        self.assertAlmostEqual(p_wall_dyn, 153.0, delta=0.1)
        self.assertAlmostEqual(k_instant, 15.3, delta=0.1)

    def test_dynamic_k_factor_rapid_heating_warmup(self) -> None:
        """Test dynamic K-factor calculation during rapid heat pump winter warmup."""
        # T_in = 20°C, T_out = 0°C, Delta T = 20K, true HLC = 20.0 W/K (wall heat loss = 400 W)
        # Heat pump delivering 2000 W, solar = 0 W
        # Room warming at rate dT/dt = +2.0 °C/h, thermal mass storage = 800 * 2.0 = +1600 W
        # P_wall_dyn = 2000 - 1600 = 400 W -> K = 400 / 20 = 20.0 W/K
        k_instant, p_storage, p_wall_dyn = calculate_dynamic_k_factor(
            t_in=20.0,
            t_out=0.0,
            p_hvac=2000.0,
            p_solar=0.0,
            c_total=800.0,
            dt_dt_c_per_h=2.0,
            hlc_theoretical=20.0,
            is_heating=True,
        )
        self.assertIsNotNone(k_instant)
        self.assertAlmostEqual(p_storage, 1600.0, delta=0.1)
        self.assertAlmostEqual(p_wall_dyn, 400.0, delta=0.1)
        self.assertAlmostEqual(k_instant, 20.0, delta=0.1)

    def test_dynamic_k_factor_small_delta_t_rejection(self) -> None:
        """Test that K-factor estimation is skipped when delta_t < 1.5K."""
        k_instant, p_storage, p_wall_dyn = calculate_dynamic_k_factor(
            t_in=22.0,
            t_out=22.5,
            p_hvac=500.0,
            p_solar=0.0,
            c_total=800.0,
            dt_dt_c_per_h=0.0,
            hlc_theoretical=15.0,
            is_heating=False,
        )
        self.assertIsNone(k_instant)

    def test_calculate_equilibrium_temperature(self) -> None:
        """Test passive equilibrium temperature calculation without HVAC."""
        # T_out = 30°C, P_solar = 300W, HLC = 15 W/K -> T_eq = 30 + 300/15 = 50°C
        t_eq = calculate_equilibrium_temperature(t_out=30.0, p_solar=300.0, hlc_total=15.0)
        self.assertAlmostEqual(t_eq, 50.0, delta=0.1)

        # Zero solar -> T_eq = T_out
        t_eq_night = calculate_equilibrium_temperature(t_out=18.0, p_solar=0.0, hlc_total=15.0)
        self.assertAlmostEqual(t_eq_night, 18.0, delta=0.1)

    def test_calculate_required_hvac_power_cooling(self) -> None:
        """Test required cooling power calculation to hold 23°C target."""
        # T_target = 23°C, T_out = 33°C, P_solar = 200W, HLC = 15 W/K
        # P_req = 15 * (33 - 23) + 200 = 350 W
        p_req = calculate_required_hvac_power(
            t_target=23.0,
            t_out=33.0,
            p_solar=200.0,
            hlc_total=15.0,
            is_heating=False,
        )
        self.assertAlmostEqual(p_req, 350.0, delta=0.1)

    def test_calculate_required_hvac_power_heating(self) -> None:
        """Test required heating power calculation in winter to hold 22°C target."""
        # T_target = 22°C, T_out = -8°C, P_solar = 100W, HLC = 20 W/K
        # P_req = 20 * (22 - (-8)) - 100 = 600 - 100 = 500 W
        p_req = calculate_required_hvac_power(
            t_target=22.0,
            t_out=-8.0,
            p_solar=100.0,
            hlc_total=20.0,
            is_heating=True,
        )
        self.assertAlmostEqual(p_req, 500.0, delta=0.1)

    def test_insufficient_cooling_capacity_alert(self) -> None:
        """Test insufficient capacity alert when heat gain exceeds max AC capacity."""
        inputs = ThermodynamicInputs(
            t_in=25.0,
            t_out=42.0,
            solar_irradiance=1000.0,
            curtains_closed=False,
            ac_power=1000.0,
            is_heating=False,
        )
        # AC max cooling = 2000 W, but total gain will be > 2000 W
        result = calculate_thermal_balance(
            self.geometry,
            inputs,
            ac_max_cooling=2000.0,
            ac_airflow_m3h=300.0,
        )
        self.assertTrue(result.is_capacity_insufficient)
        self.assertGreater(result.p_gain, 2000.0)

    def test_estimate_solar_irradiance_noon_summer(self) -> None:
        """Test Clear-Sky solar irradiance estimation on a sunny summer noon (elevation 65°)."""
        irr = estimate_solar_irradiance(sun_elevation_deg=65.0, cloud_coverage_pct=0.0)
        self.assertGreater(irr, 850.0)
        self.assertLess(irr, 1050.0)

    def test_estimate_solar_irradiance_night_and_zero(self) -> None:
        """Test solar irradiance estimation when sun is at or below horizon."""
        self.assertEqual(estimate_solar_irradiance(sun_elevation_deg=0.0, cloud_coverage_pct=0.0), 0.0)
        self.assertEqual(estimate_solar_irradiance(sun_elevation_deg=-15.0, cloud_coverage_pct=0.0), 0.0)

    def test_estimate_solar_irradiance_cloud_attenuation(self) -> None:
        """Test cloud cover attenuation reduces clear-sky irradiance."""
        irr_clear = estimate_solar_irradiance(sun_elevation_deg=50.0, cloud_coverage_pct=0.0)
        irr_partly = estimate_solar_irradiance(sun_elevation_deg=50.0, cloud_coverage_pct=50.0)
        irr_overcast = estimate_solar_irradiance(sun_elevation_deg=50.0, cloud_coverage_pct=100.0)

        self.assertGreater(irr_clear, irr_partly)
        self.assertGreater(irr_partly, irr_overcast)
        # 100% overcast attenuates by ~75%
        self.assertAlmostEqual(irr_overcast, irr_clear * 0.25, delta=irr_clear * 0.05)

    def test_realistic_heating_and_cooling_cop_with_pinch_and_frost(self) -> None:
        """Test realistic heat pump COP with coil pinch, standby subtraction, and frost penalty."""
        # Real HA scenario: T_in=19.25°C, T_out=2.31°C, RH_out=90% (humid frost zone), P=530W
        inputs_frost = ThermodynamicInputs(
            t_in=19.25,
            t_out=2.31,
            rh_out=90.0,
            has_rh_out=True,
            solar_irradiance=0.0,
            ac_power=530.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf_frost = calculate_ac_performance(inputs_frost, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertGreaterEqual(perf_frost.cop, 2.8)
        self.assertLessEqual(perf_frost.cop, 3.8)

        # Dry air outside the frost zone should yield a slightly higher COP than 90% RH at +2.3°C
        inputs_dry = ThermodynamicInputs(
            t_in=19.25,
            t_out=2.31,
            rh_out=45.0,
            has_rh_out=True,
            solar_irradiance=0.0,
            ac_power=530.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf_dry = calculate_ac_performance(inputs_dry, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertGreater(perf_dry.cop, perf_frost.cop)

        # Startup fan/electronics power (40W) should produce low heating output after 25W overhead
        inputs_startup = ThermodynamicInputs(
            t_in=19.25,
            t_out=2.31,
            solar_irradiance=0.0,
            ac_power=40.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf_startup = calculate_ac_performance(inputs_startup, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertLess(perf_startup.p_heating, 80.0)

        # Cooling at T_in=24°C, T_out=32°C should yield realistic COP (not clamped at 5.0)
        inputs_cool_hot = ThermodynamicInputs(
            t_in=24.0,
            t_out=32.0,
            solar_irradiance=0.0,
            ac_power=600.0,
            is_heating=False,
        )
        perf_cool_hot = calculate_ac_performance(inputs_cool_hot, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertGreaterEqual(perf_cool_hot.cop, 3.2)
        self.assertLessEqual(perf_cool_hot.cop, 4.3)

        # Cooler outdoor (T_out=20°C) should yield higher cooling COP than warmer outdoor (T_out=28°C)
        inputs_cool_mild = ThermodynamicInputs(
            t_in=24.0,
            t_out=20.0,
            solar_irradiance=0.0,
            ac_power=600.0,
            is_heating=False,
        )
        perf_cool_mild = calculate_ac_performance(inputs_cool_mild, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertGreater(perf_cool_mild.cop, perf_cool_hot.cop)

    def test_measured_t_ac_exit_psychrometrics_heating_and_cooling(self) -> None:
        """Test that measured louver exit temp conserves w_in in heating and caps exit RH in cooling."""
        # Heating from 20°C (50% RH) to 40°C: air mass flow ~ 0.1233 kg/s, cp*dT ~ 20.12 kJ/kg -> ~2500 W (NOT ~7500 W)
        inputs_heat = ThermodynamicInputs(
            t_in=20.0,
            t_out=2.0,
            rh_in=50.0,
            has_rh_in=True,
            t_ac_exit=40.0,
            has_t_ac_exit=True,
            solar_irradiance=0.0,
            ac_power=800.0,
            is_heating=True,
            hvac_mode="heating",
        )
        perf_heat = calculate_ac_performance(inputs_heat, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)
        self.assertGreater(perf_heat.p_heating, 2200.0)
        self.assertLess(perf_heat.p_heating, 2900.0)

        # Cooling from 25°C (55% RH) to 12°C: w_exit clamped at 95% saturation at 12°C
        inputs_cool = ThermodynamicInputs(
            t_in=25.0,
            t_out=32.0,
            rh_in=55.0,
            has_rh_in=True,
            t_ac_exit=12.0,
            has_t_ac_exit=True,
            solar_irradiance=0.0,
            ac_power=800.0,
            is_heating=False,
        )
        perf_cool = calculate_ac_performance(inputs_cool, ac_max_cooling=3500.0, ac_airflow_m3h=370.0)
        self.assertGreater(perf_cool.p_cooling, 2000.0)
        self.assertLess(perf_cool.p_cooling, 3200.0)

    def test_internal_heat_gain_shifts_equilibrium_and_required_power(self) -> None:
        """Test that baseline internal heat gain affects equilibrium temp, p_env, and required HVAC power."""
        inputs_base = ThermodynamicInputs(
            t_in=20.0,
            t_out=0.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            is_heating=True,
            internal_heat_gain=0.0,
        )
        inputs_with_gain = ThermodynamicInputs(
            t_in=20.0,
            t_out=0.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            is_heating=True,
            internal_heat_gain=120.0,
        )
        res_base = calculate_thermal_balance(self.geometry, inputs_base, 3350.0, 370.0)
        res_gain = calculate_thermal_balance(self.geometry, inputs_with_gain, 3350.0, 370.0)

        self.assertAlmostEqual(res_gain.p_internal, 120.0, delta=0.1)
        self.assertAlmostEqual(res_gain.p_env - res_base.p_env, 120.0, delta=0.1)
        self.assertGreater(res_gain.t_equilibrium, res_base.t_equilibrium + 15.0)
        self.assertAlmostEqual(res_base.p_required_hvac - res_gain.p_required_hvac, 120.0, delta=0.1)

    def test_external_shutters_preserve_incident_solar(self) -> None:
        """Test that external shutters block ~97% of solar heat (small N_i residual) and preserve p_solar_incident."""
        inputs_open = ThermodynamicInputs(
            t_in=24.0,
            t_out=30.0,
            solar_irradiance=700.0,
            ac_power=0.0,
            curtains_closed=False,
        )
        inputs_ext = ThermodynamicInputs(
            t_in=24.0,
            t_out=30.0,
            solar_irradiance=700.0,
            ac_power=0.0,
            curtains_closed=True,
            curtain_type="external",
        )
        res_open = calculate_thermal_balance(self.geometry, inputs_open, 3350.0, 370.0)
        res = calculate_thermal_balance(self.geometry, inputs_ext, 3350.0, 370.0)
        self.assertGreater(res.p_solar, 0.0)
        self.assertLess(res.p_solar, res_open.p_solar * 0.05)
        self.assertGreater(res.p_solar_incident, 1000.0)

    def test_erbs_and_cloud_coverage_diffuse_fraction(self) -> None:
        """Test overcast sunlight is predominantly diffuse when cloud_coverage is high."""
        _, p_dir, p_diff, _, _, is_direct = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=80.0,
            curtain_g_factor=0.70,
            window_azimuth=180.0,
            sun_elevation_deg=25.0,
            sun_azimuth_deg=180.0,
            has_sun_position=True,
            cloud_coverage_pct=94.0,
        )
        self.assertTrue(is_direct)
        self.assertGreater(p_diff, p_dir)

    def test_ventilation_stack_effect_isotropic_wind_and_cap(self) -> None:
        """Test Larsen & Heiselberg open-window stack, wind angle ordering, isotropic fallback, and 15 ACH cap."""
        inputs_stack = ThermodynamicInputs(
            t_in=20.0,
            t_out=0.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            window_is_open=True,
            has_wind_speed=False,
        )
        res_stack = calculate_thermal_balance(self.geometry, inputs_stack, 3350.0, 370.0)
        self.assertGreater(res_stack.ventilation_ach, 1.0)
        self.assertLess(res_stack.ventilation_ach, 6.0)

        def _open_ach(wind_dir: float, has_dir: bool = True, speed: float = 4.0) -> float:
            return calculate_open_window_ach(
                window_area=self.geometry.window_area,
                ceiling_height=self.geometry.ceiling_height,
                volume=self.geometry.volume,
                delta_t_abs=0.0,
                wind_speed_ms=speed,
                has_wind_speed=True,
                wind_dir_deg=wind_dir,
                has_wind_dir=has_dir,
                window_azimuth=180.0,
            )

        # Directional ordering: windward (0°) > parallel (90°) > leeward (180°)
        ach_windward = _open_ach(180.0)
        ach_parallel = _open_ach(90.0)
        ach_leeward = _open_ach(0.0)
        self.assertGreater(ach_windward, ach_parallel)
        self.assertGreater(ach_parallel, ach_leeward)

        # Missing wind direction uses isotropic intermediate multiplier
        ach_iso = _open_ach(0.0, has_dir=False)
        self.assertGreater(ach_iso, ach_leeward)
        self.assertLess(ach_iso, ach_windward)

        # Extreme gale wind is capped at 15.0 ACH
        ach_gale = _open_ach(180.0, has_dir=True, speed=80.0)
        self.assertEqual(ach_gale, 15.0)

    def test_dynamic_adp_bf_shr(self) -> None:
        """Test ADP/BF dynamic SHR: dry hot day approaches 1.0, humid day drops and condenses."""
        dry_shr, dry_adp, dry_bf, _ = calculate_coil_adp_shr(
            t_in=28.0, rh_in=20.0, p_cooling_w=1800.0, ac_airflow_m3h=370.0
        )
        normal_shr, _, _, _ = calculate_coil_adp_shr(
            t_in=24.0, rh_in=50.0, p_cooling_w=1800.0, ac_airflow_m3h=370.0
        )
        humid_shr, humid_adp, _, _ = calculate_coil_adp_shr(
            t_in=26.0, rh_in=75.0, p_cooling_w=1800.0, ac_airflow_m3h=370.0
        )
        self.assertGreater(dry_bf, 0.08)
        self.assertLess(dry_bf, 0.28)
        self.assertEqual(dry_shr, 1.0)
        self.assertGreater(dry_shr, normal_shr)
        self.assertGreater(normal_shr, humid_shr)
        self.assertGreaterEqual(humid_shr, 0.55)
        self.assertLess(humid_adp, 26.0)
        self.assertGreaterEqual(dry_adp, 1.0)

    def test_staffell_cop_and_inverter_plr_curve(self) -> None:
        """Test Staffell (2012) heating COP curve and inverter PLR modulation peaking near 40%."""
        cop_mild = calculate_staffell_heating_cop(t_in=20.0, t_out=7.0)
        cop_cold = calculate_staffell_heating_cop(t_in=20.0, t_out=-10.0)
        self.assertGreater(cop_mild, cop_cold)
        self.assertGreater(cop_mild, 3.0)

        plf_low = calculate_inverter_plr_factor(0.10)
        plf_mid = calculate_inverter_plr_factor(0.40)
        plf_full = calculate_inverter_plr_factor(1.00)
        self.assertGreater(plf_mid, plf_full)
        self.assertGreater(plf_mid, plf_low)

        # Real unit check: part-load inverter heating (350W) yields higher COP than full-load (1000W)
        inp_part = ThermodynamicInputs(
            t_in=20.0, t_out=2.0, rh_out=50.0, solar_irradiance=0.0, ac_power=350.0, is_heating=True
        )
        inp_full = ThermodynamicInputs(
            t_in=20.0, t_out=2.0, rh_out=50.0, solar_irradiance=0.0, ac_power=1000.0, is_heating=True
        )
        perf_part = calculate_ac_performance(inp_part, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        perf_full = calculate_ac_performance(inp_full, ac_max_cooling=3350.0, ac_airflow_m3h=370.0)
        self.assertGreater(perf_part.cop, perf_full.cop)
        self.assertGreater(perf_part.plf, perf_full.plf)

    def test_aim2_closed_infiltration(self) -> None:
        """Test AIM-2 closed-window infiltration scales with wind, stack delta-T, and external exposure."""
        ach_zero = calculate_closed_infiltration_ach(0.0, 0.0, True, 2.7, 0.25)
        ach_calm = calculate_closed_infiltration_ach(20.0, 0.0, True, 2.7, 0.25)
        ach_windy = calculate_closed_infiltration_ach(20.0, 8.0, True, 2.7, 0.25)
        ach_detached = calculate_closed_infiltration_ach(20.0, 8.0, True, 2.7, 1.0)
        self.assertEqual(ach_zero, 0.0)
        self.assertGreater(ach_calm, 0.0)
        self.assertGreater(ach_windy, ach_calm)
        self.assertGreater(ach_detached, ach_windy)
        self.assertLessEqual(ach_detached, 1.5)

    def test_nocturnal_sky_lwr_cooling(self) -> None:
        """Test nocturnal sky radiative cooling is stronger on clear nights and inactive in daytime."""
        p_clear, t_sky_clear, q_clear = calculate_sky_lwr_cooling(
            hlc_closed=10.0, t_out=0.0, rh_out=50.0, cloud_coverage_pct=0.0, wind_speed_ms=1.0
        )
        p_cloudy, t_sky_cloudy, q_cloudy = calculate_sky_lwr_cooling(
            hlc_closed=10.0, t_out=0.0, rh_out=50.0, cloud_coverage_pct=100.0, wind_speed_ms=1.0
        )
        self.assertLess(p_clear, p_cloudy)
        self.assertLess(t_sky_clear, t_sky_cloudy)
        self.assertGreater(q_clear, q_cloudy)
        self.assertLess(p_clear, 0.0)

        # Daytime sunny balance has zero LWR cooling
        inp_day = ThermodynamicInputs(
            t_in=24.0, t_out=28.0, solar_irradiance=500.0, ac_power=0.0, cloud_coverage_pct=0.0
        )
        res_day = calculate_thermal_balance(self.geometry, inp_day, 3350.0, 370.0)
        self.assertEqual(res_day.p_lwr, 0.0)
        self.assertIsNone(res_day.t_sky_c)

    def test_adjacent_zone_and_dynamic_internal_power(self) -> None:
        """Test apartment inter-zone adjacent transfer and dynamic internal power sensor."""
        detached = RoomGeometry(20.0, 2.7, 3.0, 1.0, 0.3, 1.1)
        self.assertEqual(detached.hlc_adjacent, 0.0)
        self.assertGreater(self.geometry.hlc_adjacent, 0.0)

        inp_cold_adj = ThermodynamicInputs(
            t_in=22.0,
            t_out=22.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            internal_heat_gain=50.0,
            internal_power_sensor_w=150.0,
            has_internal_power_sensor=True,
            t_adjacent=16.0,
            has_t_adjacent=True,
        )
        res_cold = calculate_thermal_balance(self.geometry, inp_cold_adj, 3350.0, 370.0)
        self.assertEqual(res_cold.p_internal_baseline, 50.0)
        self.assertEqual(res_cold.p_internal_sensor, 150.0)
        self.assertEqual(res_cold.p_internal, 200.0)
        self.assertLess(res_cold.p_adjacent, 0.0)

        inp_warm_adj = ThermodynamicInputs(
            t_in=22.0,
            t_out=22.0,
            solar_irradiance=0.0,
            ac_power=0.0,
            t_adjacent=26.0,
            has_t_adjacent=True,
        )
        res_warm = calculate_thermal_balance(self.geometry, inp_warm_adj, 3350.0, 370.0)
        self.assertGreater(res_warm.p_adjacent, 0.0)

    def test_ukf_2r2c_disturbance_absorption_and_freeze_k(self) -> None:
        """Test 4-state UKF absorbs unmodeled heat spikes into Q_dist and respects freeze_k."""
        ukf = ThermalUKF(initial_t_air=21.0, initial_hlc=self.geometry.hlc_theoretical)
        k_init = ukf.k_est_w_k

        # Simulate sudden unmodeled +500W oven warming T_air faster than model predicts
        t_air = 21.0
        for _ in range(15):
            t_air += 0.12  # rapid air rise without modeled HVAC/solar
            ukf.step(
                dt_sec=60.0,
                t_air_meas=t_air,
                geometry=self.geometry,
                t_out=15.0,
                p_vent_other=0.0,
                p_solar=0.0,
                p_internal=0.0,
                p_hvac_signed=0.0,
                freeze_k=False,
            )

        # Q_dist absorbs positive disturbance, T_mass lags behind T_air, K stays close to baseline
        self.assertGreater(ukf.q_disturbance_w, 100.0)
        self.assertLess(ukf.t_mass_c, ukf.t_air_c)
        self.assertAlmostEqual(ukf.k_est_w_k, k_init, delta=1.5)

        # freeze_k holds K completely invariant even during large innovation
        k_before = ukf.k_est_w_k
        ukf.step(
            dt_sec=60.0,
            t_air_meas=17.0,
            geometry=self.geometry,
            t_out=0.0,
            p_vent_other=0.0,
            p_solar=0.0,
            p_internal=0.0,
            p_hvac_signed=0.0,
            freeze_k=True,
            hlc_vent_open=50.0,
        )
        self.assertEqual(ukf.k_est_w_k, k_before)

    def test_iso_7730_comfort_and_radiative_overheating(self) -> None:
        """Test ISO 7730 operative temperature, PMV/PPD, and radiative overheating detection."""
        comf_ok = calculate_thermal_comfort(
            t_air=24.0,
            t_mass=24.0,
            t_out=24.0,
            rh_in=50.0,
            u_window=1.1,
            window_area=3.0,
            a_mass=self.geometry.a_mass,
            p_solar_incident=0.0,
            p_solar_direct=0.0,
            curtains_closed=False,
            curtain_type="roller_gaps",
            is_heating=False,
        )
        self.assertLessEqual(abs(comf_ok.pmv), 0.5)
        self.assertLessEqual(comf_ok.ppd_pct, 10.0)
        self.assertEqual(comf_ok.comfort_category, "comfortable")
        self.assertFalse(comf_ok.radiative_overheating)

        # Strong direct sun on unshaded window raises glass temp, MRT, To, and triggers radiative overheating
        comf_hot = calculate_thermal_comfort(
            t_air=24.0,
            t_mass=24.0,
            t_out=34.0,
            rh_in=50.0,
            u_window=1.1,
            window_area=4.0,
            a_mass=self.geometry.a_mass,
            p_solar_incident=2800.0,
            p_solar_direct=2000.0,
            curtains_closed=False,
            curtain_type="roller_gaps",
            is_heating=False,
        )
        self.assertGreater(comf_hot.t_window_surface_c, 35.0)
        self.assertGreater(comf_hot.t_mrt_c, comf_hot.t_air_c)
        self.assertGreater(comf_hot.t_operative_c, comf_hot.t_air_c)
        self.assertTrue(comf_hot.radiative_overheating)

    def test_prbc_precool_preheat_advisor(self) -> None:
        """Test PRBC tariff advisor for off-peak pre-heat, pre-cool, and low-tau cutoff."""
        # Low tau room skips PRBC
        res_low = evaluate_prbc_precool_preheat(
            hour_local=4,
            t_in=21.0,
            t_out=0.0,
            t_target=21.0,
            p_solar=0.0,
            is_heating=True,
            tau_hours=2.5,
            current_rate=1.0,
            rate_min_24h=1.0,
            rate_max_24h=4.0,
        )
        self.assertFalse(res_low.recommend)
        self.assertEqual(res_low.mode, "idle")

        # Cheap night tariff in winter -> pre-heat +1.5 C
        res_heat = evaluate_prbc_precool_preheat(
            hour_local=3,
            t_in=21.0,
            t_out=0.0,
            t_target=21.0,
            p_solar=0.0,
            is_heating=True,
            tau_hours=20.0,
            current_rate=2.16,
            rate_min_24h=2.16,
            rate_max_24h=4.32,
        )
        self.assertTrue(res_heat.recommend)
        self.assertEqual(res_heat.mode, "preheat")
        self.assertEqual(res_heat.setpoint_offset_c, 1.5)

        # Cheap morning tariff in summer -> pre-cool -1.5 C
        res_cool = evaluate_prbc_precool_preheat(
            hour_local=5,
            t_in=24.0,
            t_out=26.0,
            t_target=24.0,
            p_solar=0.0,
            is_heating=False,
            tau_hours=20.0,
            current_rate=2.16,
            rate_min_24h=2.16,
            rate_max_24h=4.32,
        )
        self.assertTrue(res_cool.recommend)
        self.assertEqual(res_cool.mode, "precool")
        self.assertEqual(res_cool.setpoint_offset_c, -1.5)

    def test_elevation_pressure_and_air_density(self) -> None:
        """Test ASHRAE atmospheric pressure and air density altitude correction."""
        p_sea = calculate_atmospheric_pressure_kpa(0.0)
        p_high = calculate_atmospheric_pressure_kpa(1525.0)
        self.assertAlmostEqual(p_sea, 101.325, delta=0.01)
        self.assertAlmostEqual(p_high, 84.3, delta=0.5)

        rho_sea = calculate_air_density(20.0, 50.0, elevation_m=0.0)
        rho_high = calculate_air_density(20.0, 50.0, elevation_m=1525.0)
        self.assertAlmostEqual(rho_sea, 1.20, delta=0.02)
        self.assertAlmostEqual(rho_high, 1.00, delta=0.03)
        self.assertLess(rho_high, rho_sea)

    def test_ineichen_perez_elevation_and_horizon_stability(self) -> None:
        """Test Ineichen-Perez clear-sky irradiance increases with altitude and stays bounded near horizon."""
        ghi_sea = estimate_solar_irradiance(sun_elevation_deg=50.0, cloud_coverage_pct=0.0, elevation_m=0.0)
        ghi_high = estimate_solar_irradiance(sun_elevation_deg=50.0, cloud_coverage_pct=0.0, elevation_m=1500.0)
        self.assertGreater(ghi_high, ghi_sea)

        # Low sun elevations must stay smooth, non-negative, and below extraterrestrial horizontal irradiance
        for elev in (0.1, 0.5, 1.0, 3.0, 5.0):
            val = estimate_solar_irradiance(sun_elevation_deg=elev, cloud_coverage_pct=0.0, elevation_m=200.0)
            self.assertGreaterEqual(val, 0.0)
            self.assertLess(val, 200.0)

    def test_perez_anisotropic_diffuse_and_angular_shgc(self) -> None:
        """Test Karlsson & Roos angular SHGC and Perez anisotropic transposition."""
        self.assertEqual(calculate_angular_shgc_ratio(0.0, 2, 4.0), 1.0)
        self.assertEqual(calculate_angular_shgc_ratio(90.0, 2, 4.0), 0.0)

        r30 = calculate_angular_shgc_ratio(30.0, 2, 4.0)
        r60 = calculate_angular_shgc_ratio(60.0, 2, 4.0)
        r75 = calculate_angular_shgc_ratio(75.0, 2, 4.0)
        self.assertGreater(r30, r60)
        self.assertGreater(r60, r75)

        # Double-silver Low-E (p=3, q=1.0) attenuates oblique 60° sun more than standard clear double (p=2, q=4.0)
        r60_clear = calculate_angular_shgc_ratio(60.0, 2, 4.0)
        r60_lowe = calculate_angular_shgc_ratio(60.0, 3, 1.0)
        self.assertLess(r60_lowe, r60_clear)
        self.assertIn("low_e_triple", GLAZING_SPECS)

        # Perez transposition: sunlit south window receives more sky diffuse than opposite shaded north window
        _, _, p_diff_south, _, _, _ = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=700.0,
            curtain_g_factor=0.70,
            window_azimuth=180.0,
            sun_elevation_deg=35.0,
            sun_azimuth_deg=180.0,
            has_sun_position=True,
        )
        _, _, p_diff_north, _, _, _ = calculate_solar_radiation(
            window_area=3.0,
            solar_irradiance=700.0,
            curtain_g_factor=0.70,
            window_azimuth=0.0,
            sun_elevation_deg=35.0,
            sun_azimuth_deg=180.0,
            has_sun_position=True,
        )
        self.assertGreater(p_diff_south, p_diff_north)

    def test_iso_13788_condensation_and_mold_risk(self) -> None:
        """Test EN ISO 13788 inner window surface temperature, dew point, and 80% mold risk threshold."""
        # Cold winter + old window (U=2.8) + high indoor RH (65%) -> condensation risk
        risk = calculate_condensation_mold_risk(t_in=21.0, t_out=-10.0, rh_in=65.0, u_window=2.8)
        self.assertTrue(risk.is_at_risk)
        self.assertTrue(risk.condensation_risk)
        self.assertTrue(risk.mold_risk)
        self.assertLessEqual(risk.t_surface_c, risk.dew_point_in_c)
        self.assertAlmostEqual(risk.f_rsi, 1.0 - 2.8 * 0.13, delta=0.01)

        # Modern triple-glazed window (U=0.8) + mild weather + dry indoor RH (40%) -> safe
        safe = calculate_condensation_mold_risk(t_in=21.0, t_out=5.0, rh_in=40.0, u_window=0.8)
        self.assertFalse(safe.is_at_risk)
        self.assertFalse(safe.condensation_risk)
        self.assertFalse(safe.mold_risk)
        self.assertGreater(safe.t_surface_c, safe.dew_point_in_c)

    def test_integral_k_factor_time_scaled_capacity(self) -> None:
        """Test integral K-factor formulation eliminates 10-min full-mass inertia distortion."""
        c_air = 18.144
        c_mass = 800.0
        dt_hours = 0.5  # 30-min rolling window
        mass_part = dt_hours / 4.0  # 0.125
        c_eff = c_air + c_mass * mass_part  # ~118.144 Wh/K
        hlc_true = 10.0

        # Active heating in winter: dT_env = -20K -> avg P_wall = -200W -> E_wall = -100 Wh
        # Room warms by +0.5K over 30 min -> E_storage = c_eff * 0.5 = +59.072 Wh
        # Required HVAC integral: E_hvac = E_storage - E_wall = 159.072 Wh
        e_hvac = c_eff * 0.5 - (hlc_true * (-20.0) * dt_hours)
        k_est, p_stor, p_wall = calculate_integral_k_factor(
            delta_t_in_k=0.5,
            int_delta_t_env_kh=-20.0 * dt_hours,
            int_p_solar_wh=0.0,
            int_p_internal_wh=0.0,
            int_p_hvac_signed_wh=e_hvac,
            dt_hours=dt_hours,
            c_air=c_air,
            c_mass=c_mass,
            hlc_theoretical=8.0,
        )
        self.assertIsNotNone(k_est)
        self.assertAlmostEqual(k_est, hlc_true, delta=0.05)
        self.assertAlmostEqual(p_wall, 200.0, delta=0.5)
        self.assertAlmostEqual(p_stor, c_eff * 0.5 / dt_hours, delta=0.5)


if __name__ == "__main__":
    unittest.main()




