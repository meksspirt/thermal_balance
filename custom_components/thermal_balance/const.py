"""Constants for Thermal Balance integration."""
from typing import Final

DOMAIN: Final = "thermal_balance"

# Configuration options
CONF_ROOM_AREA: Final = "room_area"
CONF_CEILING_HEIGHT: Final = "ceiling_height"
CONF_WINDOW_AREA: Final = "window_area"
CONF_U_WALL: Final = "u_wall"
CONF_U_WINDOW: Final = "u_window"
CONF_EXTERNAL_WALLS_FRACTION: Final = "external_walls_fraction"
CONF_AC_MAX_COOLING: Final = "ac_max_cooling"
CONF_AC_AIRFLOW: Final = "ac_airflow"
CONF_USE_EMPIRICAL_HLC: Final = "use_empirical_hlc"
CONF_INTERNAL_HEAT_GAIN: Final = "internal_heat_gain"

CONF_SENSOR_T_IN: Final = "sensor_t_in"
CONF_SENSOR_T_OUT: Final = "sensor_t_out"
CONF_SENSOR_SOLAR: Final = "sensor_solar"
CONF_SENSOR_AC_POWER: Final = "sensor_ac_power"
CONF_SENSOR_WINDOW: Final = "sensor_window"
CONF_SENSOR_RH_IN: Final = "sensor_rh_in"
CONF_SENSOR_RH_OUT: Final = "sensor_rh_out"
CONF_SENSOR_T_AC_EXIT: Final = "sensor_t_ac_exit"
CONF_SENSOR_ILLUMINANCE: Final = "sensor_illuminance"
CONF_SENSOR_WIND_SPEED: Final = "sensor_wind_speed"
CONF_SENSOR_WIND_DIRECTION: Final = "sensor_wind_direction"
CONF_SENSOR_INTERNAL_POWER: Final = "sensor_internal_power"
CONF_SENSOR_T_ADJACENT: Final = "sensor_t_adjacent"
CONF_WINDOW_AZIMUTH: Final = "window_azimuth"
CONF_ILLUMINANCE_THRESHOLD: Final = "illuminance_threshold"

CONF_ELECTRICITY_RATE: Final = "electricity_rate"
CONF_CURRENCY_SYMBOL: Final = "currency_symbol"
CONF_CURTAIN_TYPE: Final = "curtain_type"
CONF_GLAZING_TYPE: Final = "glazing_type"

CONF_SENSOR_CLIMATE: Final = "sensor_climate"
CONF_SENSOR_WEATHER: Final = "sensor_weather"
CONF_HVAC_MODE: Final = "hvac_mode"

# Defaults
DEFAULT_U_WALL: Final = 0.3
DEFAULT_U_WINDOW: Final = 1.1
DEFAULT_U_INTERNAL: Final = 1.4
DEFAULT_ROOM_AREA: Final = 20.0
DEFAULT_CEILING_HEIGHT: Final = 2.7
DEFAULT_WINDOW_AREA: Final = 3.0
DEFAULT_EXTERNAL_WALLS_FRACTION: Final = 0.25
DEFAULT_AC_MAX_COOLING: Final = 3350.0
DEFAULT_AC_AIRFLOW: Final = 370.0  # m³/h (from Cooper&Hunter spec 210/320/370/480)
DEFAULT_USE_EMPIRICAL_HLC: Final = False
DEFAULT_INTERNAL_HEAT_GAIN: Final = 0.0
DEFAULT_ILLUMINANCE_THRESHOLD: Final = 150.0
DEFAULT_ELECTRICITY_RATE: Final = 4.32
DEFAULT_CURRENCY_SYMBOL: Final = "₴"
DEFAULT_WINDOW_AZIMUTH: Final = 0.0
DEFAULT_CURTAIN_TYPE: Final = "roller_gaps"
DEFAULT_HVAC_MODE: Final = "cooling"

# Glazing types (Karlsson & Roos 2000 angular SHGC categories)
GLAZING_TYPE_STANDARD_DOUBLE: Final = "standard_double"
GLAZING_TYPE_LOW_E_SINGLE: Final = "low_e_single"
GLAZING_TYPE_LOW_E_TRIPLE: Final = "low_e_triple"
GLAZING_TYPE_TINTED: Final = "tinted"
GLAZING_TYPE_SINGLE_CLEAR: Final = "single_clear"
DEFAULT_GLAZING_TYPE: Final = GLAZING_TYPE_STANDARD_DOUBLE
GLAZING_TYPES: Final = [
    GLAZING_TYPE_STANDARD_DOUBLE,
    GLAZING_TYPE_LOW_E_SINGLE,
    GLAZING_TYPE_LOW_E_TRIPLE,
    GLAZING_TYPE_TINTED,
    GLAZING_TYPE_SINGLE_CLEAR,
]

# HVAC Modes
HVAC_MODE_COOLING: Final = "cooling"
HVAC_MODE_HEATING: Final = "heating"
HVAC_MODE_AUTO: Final = "auto"
HVAC_MODES: Final = [HVAC_MODE_COOLING, HVAC_MODE_HEATING, HVAC_MODE_AUTO]

# Select keys and options
SELECT_HVAC_MODE: Final = "hvac_mode"
SELECT_CURTAIN_TYPE: Final = "curtain_type"
CURTAIN_TYPES: Final = ["roller_gaps", "blackout", "blackout_light", "standard", "blinds", "external"]

# Button keys
BUTTON_RESET_DAILY: Final = "reset_daily"
BUTTON_RESET_K_FACTOR: Final = "reset_k_factor"

# Number keys
NUMBER_ELECTRICITY_RATE: Final = "electricity_rate"

# Sensor keys
SENSOR_INSTANT_HEAT_GAIN: Final = "instant_heat_gain"
SENSOR_AC_HEAT_OUTPUT: Final = "ac_heat_output"
SENSOR_INSTANT_NET_BALANCE: Final = "instant_net_balance"
SENSOR_AC_CARNOT_COP: Final = "ac_carnot_cop"
SENSOR_TIME_TO_1DEG: Final = "time_to_1deg"
SENSOR_DAILY_THERMAL_BALANCE: Final = "daily_thermal_balance"
SENSOR_NET_THERMAL_BALANCE: Final = "net_thermal_balance"
SENSOR_TOTAL_HEAT_ABSORBED: Final = "total_heat_absorbed"
SENSOR_TOTAL_HEAT_LOST: Final = "total_heat_lost"
SENSOR_AC_THERMAL_ENERGY_TOTAL: Final = "ac_thermal_energy_total"
SENSOR_AC_CONDENSATION_RATE: Final = "ac_condensation_rate"
SENSOR_EMPIRICAL_K_FACTOR: Final = "empirical_k_factor"
SENSOR_TEMP_CHANGE_RATE: Final = "temp_change_rate"
SENSOR_EQUILIBRIUM_TEMPERATURE: Final = "equilibrium_temperature"
SENSOR_REQUIRED_AC_POWER: Final = "required_ac_power"

SENSOR_AC_ENERGY_COST: Final = "ac_energy_cost"
SENSOR_SHADING_DAILY_SAVINGS: Final = "shading_daily_savings"
SENSOR_OPERATIVE_TEMPERATURE: Final = "operative_temperature"
SENSOR_THERMAL_RESISTANCE_R: Final = "thermal_resistance_r"
SENSOR_THERMAL_CAPACITY_C: Final = "thermal_capacity_c"
SENSOR_THERMAL_TIME_CONSTANT_TAU: Final = "thermal_time_constant_tau"
SENSOR_EFFECTIVE_SOLAR_APERTURE: Final = "effective_solar_aperture"

# Binary sensor keys
BINARY_SENSOR_RECOMMEND_OPEN_WINDOW: Final = "recommend_open_window"
BINARY_SENSOR_RECOMMEND_CLOSE_CURTAINS: Final = "recommend_close_curtains"
BINARY_SENSOR_INSUFFICIENT_COOLING_CAPACITY: Final = "insufficient_cooling_capacity"
BINARY_SENSOR_CONDENSATION_MOLD_RISK: Final = "condensation_mold_risk"
BINARY_SENSOR_RECOMMEND_PRECOOL_PREHEAT: Final = "recommend_precool_preheat"

# Service names
SERVICE_RESET_ACCUMULATORS: Final = "reset_accumulators"
SERVICE_RECALIBRATE_K_FACTOR: Final = "recalibrate_k_factor"
SERVICE_CALCULATE_COOLING_NEEDS: Final = "calculate_cooling_needs"
SERVICE_GET_DIAGNOSTIC_REPORT: Final = "get_diagnostic_report"
