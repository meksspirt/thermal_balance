"""Pure Python thermodynamic model for Thermal Balance integration."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

@dataclass(frozen=True)
class CurtainOpticalSpec:
    """ISO 15099 / Kotey & Wright (2009) optical and secondary heat-transfer parameters."""

    tau_direct: float
    reflectance: float
    absorptance: float
    inward_fraction_ni: float
    is_external: bool = False

    def effective_components(self, wind_speed_ms: float = 0.0) -> tuple[float, float, float]:
        """Return (tau_mult, secondary_inward_mult, total_mult) multipliers on window glazing SHGC."""
        if self.is_external:
            n_eff = self.inward_fraction_ni / (1.0 + 0.15 * max(0.0, wind_speed_ms))
        else:
            n_eff = self.inward_fraction_ni
        tau_mult = self.tau_direct
        secondary_mult = self.absorptance * n_eff
        total_mult = min(1.0, tau_mult + secondary_mult)
        return tau_mult, secondary_mult, total_mult


CURTAIN_OPTICAL_SPECS: dict[str, CurtainOpticalSpec] = {
    "external": CurtainOpticalSpec(
        tau_direct=0.00,
        reflectance=0.45,
        absorptance=0.55,
        inward_fraction_ni=0.05,
        is_external=True,
    ),
    "blackout_light": CurtainOpticalSpec(
        tau_direct=0.01,
        reflectance=0.62,
        absorptance=0.37,
        inward_fraction_ni=0.78,
    ),
    "roller_gaps": CurtainOpticalSpec(
        tau_direct=0.12,
        reflectance=0.42,
        absorptance=0.46,
        inward_fraction_ni=0.82,
    ),
    "standard": CurtainOpticalSpec(
        tau_direct=0.18,
        reflectance=0.35,
        absorptance=0.47,
        inward_fraction_ni=0.80,
    ),
    "blinds": CurtainOpticalSpec(
        tau_direct=0.25,
        reflectance=0.35,
        absorptance=0.40,
        inward_fraction_ni=0.85,
    ),
    "blackout": CurtainOpticalSpec(
        tau_direct=0.01,
        reflectance=0.15,
        absorptance=0.84,
        inward_fraction_ni=0.72,
    ),
}

# Derived legacy lookup at reference g0 = 0.70, wind = 0.0 m/s:
# (effective g_sys when closed, saved fraction of incident solar radiation)
CURTAIN_TYPE_FACTORS: dict[str, tuple[float, float]] = {
    key: (
        round(0.70 * spec.effective_components(0.0)[2], 3),
        round(0.70 * (1.0 - spec.effective_components(0.0)[2]), 3),
    )
    for key, spec in CURTAIN_OPTICAL_SPECS.items()
}


def calculate_curtain_optical_factors(
    curtain_type: str,
    curtains_closed: bool,
    g0_window: float = 0.70,
    wind_speed_ms: float = 0.0,
) -> tuple[float, float, float, float]:
    """Return (g_effective, saved_fraction_of_incident, tau_share, secondary_share)."""
    if not curtains_closed:
        return g0_window, 0.0, 1.0, 0.0

    spec = CURTAIN_OPTICAL_SPECS.get(curtain_type, CURTAIN_OPTICAL_SPECS["roller_gaps"])
    tau_mult, sec_mult, total_mult = spec.effective_components(wind_speed_ms)
    g_eff = g0_window * total_mult
    saved_frac = g0_window * (1.0 - total_mult)
    if total_mult > 0.0:
        tau_share = tau_mult / total_mult
        sec_share = sec_mult / total_mult
    else:
        tau_share = 0.0
        sec_share = 0.0
    return g_eff, saved_frac, tau_share, sec_share


@dataclass(frozen=True)
class GlazingSpec:
    """Glazing parameters for Karlsson & Roos (2000) angular SHGC model."""

    g0: float
    panes_p: int
    coating_q: float


GLAZING_SPECS: dict[str, GlazingSpec] = {
    "standard_double": GlazingSpec(g0=0.70, panes_p=2, coating_q=4.0),
    "low_e_single": GlazingSpec(g0=0.60, panes_p=2, coating_q=2.5),
    "low_e_triple": GlazingSpec(g0=0.50, panes_p=3, coating_q=1.0),
    "tinted": GlazingSpec(g0=0.50, panes_p=2, coating_q=2.0),
    "single_clear": GlazingSpec(g0=0.82, panes_p=1, coating_q=4.0),
}


def calculate_angular_shgc_ratio(
    aoi_deg: float,
    panes_p: int = 2,
    coating_q: float = 4.0,
) -> float:
    """Calculate SHGC(theta)/SHGC(0) using Karlsson & Roos (2000) polynomial model."""
    if aoi_deg <= 0.0:
        return 1.0
    if aoi_deg >= 90.0:
        return 0.0

    x = aoi_deg / 90.0
    alpha = 5.2 + 0.7 * coating_q
    beta = 2.0
    gamma = 5.26 + 0.06 * panes_p + (0.73 + 0.04 * panes_p) * coating_q
    a = 8.0
    b = 0.25 / max(0.5, coating_q)
    c = 1.0 - a - b
    ratio = 1.0 - a * (x ** alpha) - b * (x ** beta) - c * (x ** gamma)
    return max(0.0, min(1.0, ratio))


# Perez et al. (1990) diffuse sky irradiance transposition coefficients (Table 6)
_PEREZ_EPS_BINS: tuple[float, ...] = (1.065, 1.230, 1.500, 1.950, 2.800, 4.500, 6.200)
_PEREZ_COEFFS: tuple[tuple[float, float, float, float, float, float], ...] = (
    (-0.008, 0.588, -0.062, -0.060, 0.072, -0.022),
    (0.130, 0.683, -0.151, -0.019, 0.066, -0.029),
    (0.330, 0.487, -0.221, 0.055, -0.064, -0.026),
    (0.568, 0.187, -0.295, 0.109, -0.152, -0.014),
    (0.873, -0.392, -0.362, 0.226, -0.462, 0.001),
    (1.132, -1.237, -0.412, 0.288, -0.823, 0.056),
    (1.060, -1.600, -0.359, 0.264, -1.127, 0.131),
    (0.678, -0.327, -0.250, 0.156, -1.377, 0.251),
)


def calculate_atmospheric_pressure_kpa(elevation_m: float = 0.0) -> float:
    """Calculate standard atmospheric pressure (kPa) from altitude in meters (ASHRAE Fundamentals)."""
    z = max(-500.0, min(5000.0, elevation_m))
    return 101.325 * ((1.0 - 2.25577e-5 * z) ** 5.2559)


def calculate_air_density(t_c: float, rh: float = 50.0, elevation_m: float = 0.0) -> float:
    """Calculate moist air density (kg/m³) with altitude correction (ASHRAE Fundamentals)."""
    p_kpa = calculate_atmospheric_pressure_kpa(elevation_m)
    w = calculate_humidity_ratio(t_c, rh, p_kpa)
    v = 0.287042 * (t_c + 273.15) * (1.0 + 1.607858 * w) / max(10.0, p_kpa)
    return max(0.6, min(1.6, (1.0 + w) / v))


def calculate_air_volumetric_heat_capacity_wh_m3k(
    t_c: float = 20.0,
    rh: float = 50.0,
    elevation_m: float = 0.0,
) -> float:
    """Calculate air volumetric heat capacity (W·h/(m³·K)) adjusted for altitude."""
    rho = calculate_air_density(t_c, rh, elevation_m)
    return rho * 1.006 / 3.6


def calculate_dew_point(t_c: float, rh: float) -> float:
    """Calculate dew point in Celsius using Magnus-Tetens formula."""
    if rh <= 0:
        return t_c
    rh_clamped = max(1.0, min(100.0, rh))
    alpha = ((17.27 * t_c) / (237.7 + t_c)) + math.log(rh_clamped / 100.0)
    return (237.7 * alpha) / (17.27 - alpha)


def calculate_humidity_ratio(t_c: float, rh: float, p_kpa: float = 101.325) -> float:
    """Calculate humidity ratio W (kg water / kg dry air)."""
    rh_clamped = max(1.0, min(100.0, rh))
    p_ws = 0.61078 * math.exp((17.27 * t_c) / (t_c + 237.3))  # kPa
    p_w = (rh_clamped / 100.0) * p_ws  # kPa
    if p_kpa <= p_w:
        return 0.0
    return 0.622 * (p_w / (p_kpa - p_w))


def calculate_enthalpy(t_c: float, rh: float, p_kpa: float = 101.325) -> float:
    """Calculate moist air specific enthalpy h (kJ/kg dry air)."""
    w = calculate_humidity_ratio(t_c, rh, p_kpa)
    return 1.006 * t_c + w * (2501.0 + 1.86 * t_c)


def calculate_saturated_enthalpy(t_c: float, p_kpa: float = 101.325) -> float:
    """Calculate saturated moist air specific enthalpy (RH = 100%) in kJ/kg."""
    return calculate_enthalpy(t_c, 100.0, p_kpa)


def calculate_coil_adp_shr(
    t_in: float,
    rh_in: float,
    p_cooling_w: float,
    ac_airflow_m3h: float,
    rho_air: float = 1.20,
    p_kpa: float = 101.325,
) -> tuple[float, float, float, float]:
    """Calculate dynamic SHR, apparatus dew point, bypass factor, and exit temp using ADP/BF method."""
    air_mass_flow = max(1e-4, rho_air * (ac_airflow_m3h / 3600.0))
    bf = max(0.08, min(0.28, 0.12 + 0.06 * (ac_airflow_m3h / 400.0)))

    if p_cooling_w <= 1.0:
        return 1.0, t_in, bf, t_in

    h_in = calculate_enthalpy(t_in, rh_in, p_kpa)
    w_in = calculate_humidity_ratio(t_in, rh_in, p_kpa)
    dp_in = calculate_dew_point(t_in, rh_in)
    delta_h_tot = p_cooling_w / (1000.0 * air_mass_flow)
    h_adp_target = h_in - (delta_h_tot / max(0.5, 1.0 - bf))

    low = 1.0
    high = max(1.0, t_in)
    if calculate_saturated_enthalpy(low, p_kpa) >= h_adp_target:
        t_adp = low
    elif calculate_saturated_enthalpy(high, p_kpa) <= h_adp_target:
        t_adp = high
    else:
        t_adp = 0.5 * (low + high)
        for _ in range(14):
            t_mid = 0.5 * (low + high)
            if calculate_saturated_enthalpy(t_mid, p_kpa) > h_adp_target:
                high = t_mid
            else:
                low = t_mid
            t_adp = t_mid

    cp_m = 1.006 + 1.86 * w_in
    if t_adp >= dp_in:
        t_exit = max(4.0, min(t_in, t_in - delta_h_tot / cp_m))
        return 1.0, t_adp, bf, t_exit

    t_exit = max(4.0, min(t_in, t_adp + bf * (t_in - t_adp)))
    w_adp = calculate_humidity_ratio(t_adp, 100.0, p_kpa)
    w_exit = min(w_in, w_adp + bf * (w_in - w_adp))
    h_exit = 1.006 * t_exit + w_exit * (2501.0 + 1.86 * t_exit)
    dh_sens = cp_m * max(0.0, t_in - t_exit)
    dh_tot = max(1e-4, h_in - h_exit)
    shr = max(0.55, min(1.0, dh_sens / dh_tot))
    return shr, t_adp, bf, t_exit


def calculate_inverter_plr_factor(plr: float) -> float:
    """Return inverter part-load efficiency factor (PLF), peaking smoothly around 40% load."""
    r = max(0.05, min(1.20, plr))
    if r >= 0.40:
        return max(0.85, min(1.20, 1.18 - 0.50 * ((r - 0.40) ** 2)))
    return max(0.80, min(1.20, 1.18 - 2.60 * ((0.40 - r) ** 2)))


def calculate_staffell_heating_cop(t_in: float, t_out: float) -> float:
    """Estimate air-source heat pump COP using Staffell et al. (2012) regression."""
    dt_eff = max(15.0, min(65.0, (t_in - t_out) + 15.0))
    cop = 6.81 - 0.121 * dt_eff + 0.000630 * (dt_eff ** 2)
    return max(1.2, min(5.5, cop))


def calculate_closed_infiltration_ach(
    delta_t_abs: float,
    wind_speed_ms: float,
    has_wind_speed: bool,
    ceiling_height: float,
    external_walls_fraction: float,
) -> float:
    """Calculate background closed-window infiltration (ACH) using simplified AIM-2."""
    n = 0.67
    exp_factor = max(0.35, min(1.0, 0.25 + 0.75 * external_walls_fraction))
    ach_stack = 0.028 * exp_factor * ((max(0.0, delta_t_abs) * max(1.5, ceiling_height) / 2.7) ** n)
    v_eff = max(0.0, wind_speed_ms) if has_wind_speed else 0.0
    ach_wind = 0.055 * exp_factor * (v_eff ** (2.0 * n))
    ach = ((ach_stack ** (1.0 / n)) + (ach_wind ** (1.0 / n))) ** n
    return min(1.5, max(0.0, ach))


def calculate_open_window_ach(
    window_area: float,
    ceiling_height: float,
    volume: float,
    delta_t_abs: float,
    wind_speed_ms: float,
    has_wind_speed: bool,
    wind_dir_deg: float,
    has_wind_dir: bool,
    window_azimuth: float,
) -> float:
    """Calculate single-sided open-window ventilation (ACH) per Larsen & Heiselberg (2008) / EN 16798-7."""
    a_open = max(0.25, min(2.0, window_area * 0.25))
    h_open = max(0.8, min(1.8, ceiling_height * 0.45))
    c_d = 0.60

    if not has_wind_speed:
        v_wind = 0.0
        dir_mult = 0.60
    else:
        v_wind = max(0.0, wind_speed_ms)
        if not has_wind_dir:
            dir_mult = 0.60
        else:
            beta = abs(wind_dir_deg - window_azimuth) % 360.0
            if beta > 180.0:
                beta = 360.0 - beta
            if beta <= 60.0:
                dir_mult = 0.70 + 0.30 * math.cos(math.radians(beta))
            elif beta <= 120.0:
                dir_mult = 0.55
            else:
                dir_mult = 0.45

    v_wind_sq = 0.0022 * (dir_mult ** 2) * (v_wind ** 2)
    v_stack_sq = 0.0035 * h_open * max(0.0, delta_t_abs)
    v_turb_sq = 0.005
    q_m3s = 0.5 * c_d * a_open * math.sqrt(v_wind_sq + v_stack_sq + v_turb_sq)
    return min(15.0, (q_m3s * 3600.0) / max(1.0, volume))


def calculate_sky_lwr_cooling(
    hlc_closed: float,
    t_out: float,
    rh_out: float,
    cloud_coverage_pct: float,
    wind_speed_ms: float = 0.0,
    f_sky: float = 0.5,
) -> tuple[float, float, float]:
    """Calculate nocturnal longwave sky radiative cooling (p_lwr_w, t_sky_c, q_lwr_surf_wm2)."""
    t_out_k = t_out + 273.15
    dp_out = calculate_dew_point(t_out, rh_out)
    dp_term = dp_out / 100.0
    eps_clear = max(0.65, min(0.98, 0.711 + 0.56 * dp_term + 0.73 * (dp_term ** 2)))
    n_cloud = max(0.0, min(1.0, cloud_coverage_pct / 100.0))
    eps_sky = min(0.99, eps_clear + (1.0 - eps_clear) * 0.85 * (n_cloud ** 2))
    t_sky_k = t_out_k * (eps_sky ** 0.25)

    sigma = 5.670374e-8
    eps_surf = 0.90
    q_lwr_surf = max(0.0, f_sky * eps_surf * sigma * ((t_out_k ** 4) - (t_sky_k ** 4)))
    h_se = 5.7 + 3.8 * max(0.0, wind_speed_ms) + 5.0
    dt_sky = q_lwr_surf / h_se
    p_lwr_w = -hlc_closed * dt_sky
    return p_lwr_w, t_sky_k - 273.15, q_lwr_surf


@dataclass(frozen=True)
class RoomGeometry:
    """Room geometric and physical parameters."""

    room_area: float
    ceiling_height: float
    window_area: float
    external_walls_fraction: float
    u_wall: float
    u_window: float
    u_internal: float = 1.4

    @property
    def volume(self) -> float:
        """Room air volume in m³."""
        return self.room_area * self.ceiling_height

    @property
    def c_air(self) -> float:
        """Thermal capacity of air in W·h/K."""
        return 0.336 * self.volume

    @property
    def c_mass(self) -> float:
        """Thermal capacity of walls/furniture mass in W·h/K."""
        return self.room_area * 40.0

    @property
    def c_total(self) -> float:
        """Total room thermal capacity in W·h/K."""
        return self.c_air + self.c_mass

    @property
    def a_wall(self) -> float:
        """External wall surface area in m²."""
        total_external = (4.0 * math.sqrt(max(0.1, self.room_area)) * self.ceiling_height) * self.external_walls_fraction
        return max(0.0, total_external - self.window_area)

    @property
    def hlc_theoretical(self) -> float:
        """Theoretical Heat Loss Coefficient in W/K."""
        return (self.a_wall * self.u_wall) + (self.window_area * self.u_window)

    @property
    def a_internal_wall(self) -> float:
        """Internal partition wall surface area facing adjacent rooms/apartments (m²)."""
        perimeter = 4.0 * math.sqrt(max(0.1, self.room_area)) * self.ceiling_height
        return max(0.0, perimeter * max(0.0, 1.0 - self.external_walls_fraction))

    @property
    def hlc_adjacent(self) -> float:
        """Heat transfer coefficient to adjacent indoor zones (W/K)."""
        return self.a_internal_wall * self.u_internal

    @property
    def a_mass(self) -> float:
        """Effective internal thermal mass surface area per ISO 13790 (m²)."""
        return 4.5 * self.room_area

    @property
    def h_air_mass(self) -> float:
        """Air-to-mass coupling conductance per ISO 13790 (W/K)."""
        return 3.45 * self.a_mass

    def tau_hours(self, hlc_w_k: float) -> float:
        """Return thermal time constant tau = C_total / HLC in hours."""
        return self.c_total / max(0.5, hlc_w_k)

    def effective_solar_aperture(self, g0: float = 0.70) -> float:
        """Return effective solar aperture A_sol = window_area * g0 in m²."""
        return self.window_area * max(0.0, g0)


def _cholesky_lower_4x4(mat: list[list[float]]) -> list[list[float]]:
    """Compute lower-triangular Cholesky factor of a 4x4 symmetric matrix with jitter fallback."""
    n = 4
    for jitter in (0.0, 1e-9, 1e-7, 1e-5, 1e-3):
        l_mat = [[0.0] * n for _ in range(n)]
        ok = True
        for i in range(n):
            for j in range(i + 1):
                s = sum(l_mat[i][k] * l_mat[j][k] for k in range(j))
                if i == j:
                    val = mat[i][i] + jitter - s
                    if val <= 0.0:
                        ok = False
                        break
                    l_mat[i][j] = math.sqrt(val)
                else:
                    if l_mat[j][j] <= 0.0:
                        ok = False
                        break
                    l_mat[i][j] = (mat[i][j] - s) / l_mat[j][j]
            if not ok:
                break
        if ok:
            return l_mat
    return [[math.sqrt(max(1e-9, mat[i][i])) if i == j else 0.0 for j in range(n)] for i in range(n)]


class ThermalUKF:
    """Compact pure-Python 4-state 2R2C Unscented Kalman Filter.

    State vector x = [T_air (°C), T_mass (°C), K (W/K), Q_dist (W)].
    Separates process noise per Radecki & Hencey (2012) so sudden unmodeled
    heat spikes are absorbed into Q_dist instead of corrupting K.
    """

    def __init__(self, initial_t_air: float = 20.0, initial_hlc: float = 10.0) -> None:
        """Initialize UKF state and covariance."""
        hlc_safe = max(0.5, initial_hlc)
        self.x: list[float] = [initial_t_air, initial_t_air, hlc_safe, 0.0]
        self.p: list[list[float]] = [
            [0.25, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, (0.25 * hlc_safe) ** 2, 0.0],
            [0.0, 0.0, 0.0, 40000.0],
        ]

    @property
    def t_air_c(self) -> float:
        """Filtered indoor air temperature (°C)."""
        return self.x[0]

    @property
    def t_mass_c(self) -> float:
        """Estimated internal building mass temperature (°C)."""
        return self.x[1]

    @property
    def k_est_w_k(self) -> float:
        """UKF-estimated envelope Heat Loss Coefficient K (W/K)."""
        return self.x[2]

    @property
    def q_disturbance_w(self) -> float:
        """Estimated unmodeled disturbance heat flux Q_dist (W)."""
        return self.x[3]

    def reset(self, t_air: float, hlc: float) -> None:
        """Reset UKF state and covariance."""
        hlc_safe = max(0.5, hlc)
        self.x = [t_air, t_air, hlc_safe, 0.0]
        self.p = [
            [0.25, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, (0.25 * hlc_safe) ** 2, 0.0],
            [0.0, 0.0, 0.0, 40000.0],
        ]

    def restore(self, t_air: float, t_mass: float, hlc: float, q_dist: float) -> None:
        """Restore persisted UKF state while preserving healthy initial covariance."""
        hlc_safe = max(0.5, hlc)
        self.x = [t_air, t_mass, hlc_safe, max(-1500.0, min(1500.0, q_dist))]
        self.p = [
            [0.25, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, (0.25 * hlc_safe) ** 2, 0.0],
            [0.0, 0.0, 0.0, 40000.0],
        ]

    @staticmethod
    def _propagate_2r2c(
        state: list[float],
        dt_sec: float,
        geometry: RoomGeometry,
        t_out: float,
        p_vent_other: float,
        p_solar: float,
        p_internal: float,
        p_hvac_signed: float,
        hlc_vent_open: float = 0.0,
    ) -> list[float]:
        """Propagate one sigma point through the 2R2C ODE using stable sub-stepping."""
        dt_clamped = max(1.0, min(300.0, dt_sec))
        n_sub = max(1, int(math.ceil(dt_clamped / 10.0)))
        dt_sub = dt_clamped / n_sub

        c_air_ws = max(1.0, geometry.c_air * 3600.0)
        c_mass_ws = max(10.0, geometry.c_mass * 3600.0)
        h_im = geometry.h_air_mass
        f_conv = 0.50
        decay = math.exp(-dt_sub / 7200.0)

        t_a, t_m, k_val, q_dist = state[0], state[1], max(0.5, state[2]), state[3]
        q_split = p_solar + p_internal
        for _ in range(n_sub):
            q_im = h_im * (t_m - t_a)
            q_env = (k_val + max(0.0, hlc_vent_open)) * (t_out - t_a)
            dt_a = (q_im + q_env + p_vent_other + p_hvac_signed + f_conv * q_split + q_dist) * (dt_sub / c_air_ws)
            dt_m = (-q_im + (1.0 - f_conv) * q_split) * (dt_sub / c_mass_ws)
            t_a += dt_a
            t_m += dt_m
            q_dist *= decay
        return [t_a, t_m, k_val, q_dist]

    def step(
        self,
        dt_sec: float,
        t_air_meas: float,
        geometry: RoomGeometry,
        t_out: float,
        p_vent_other: float,
        p_solar: float,
        p_internal: float,
        p_hvac_signed: float,
        freeze_k: bool = False,
        hlc_vent_open: float = 0.0,
    ) -> tuple[float, float, float, float]:
        """Run one scaled UT predict-update cycle using scalar T_air measurement."""
        n = 4
        alpha = 0.5
        beta = 2.0
        kappa = 0.0
        lam = (alpha ** 2) * (n + kappa) - n
        scale = math.sqrt(n + lam)

        wm = [lam / (n + lam)] + [0.5 / (n + lam)] * (2 * n)
        wc = [lam / (n + lam) + (1.0 - alpha ** 2 + beta)] + [0.5 / (n + lam)] * (2 * n)

        l_mat = _cholesky_lower_4x4(self.p)
        sigmas: list[list[float]] = [list(self.x)]
        for col in range(n):
            sigmas.append([self.x[row] + scale * l_mat[row][col] for row in range(n)])
        for col in range(n):
            sigmas.append([self.x[row] - scale * l_mat[row][col] for row in range(n)])

        prop_sigmas = [
            self._propagate_2r2c(
                sp,
                dt_sec,
                geometry,
                t_out,
                p_vent_other,
                p_solar,
                p_internal,
                p_hvac_signed,
                hlc_vent_open=hlc_vent_open,
            )
            for sp in sigmas
        ]

        x_pred = [sum(wm[k] * prop_sigmas[k][i] for k in range(2 * n + 1)) for i in range(n)]

        dt_h = min(300.0, max(1.0, dt_sec)) / 3600.0
        q_diag = [
            0.02 * dt_h,
            0.005 * dt_h,
            0.0 if freeze_k else 1e-4 * dt_h,
            2500.0 * dt_h,
        ]
        p_pred = [[0.0] * n for _ in range(n)]
        for k in range(2 * n + 1):
            dx = [prop_sigmas[k][i] - x_pred[i] for i in range(n)]
            w = wc[k]
            for i in range(n):
                for j in range(n):
                    p_pred[i][j] += w * dx[i] * dx[j]
        for i in range(n):
            p_pred[i][i] += q_diag[i]

        # Scalar measurement update: z = T_air_meas, R_meas = 0.04 K²
        k_saved = self.x[2]
        r_meas = 0.04
        s_var = max(1e-6, p_pred[0][0] + r_meas)
        k_gain = [p_pred[i][0] / s_var for i in range(n)]
        if freeze_k:
            k_gain[2] = 0.0
        innov = t_air_meas - x_pred[0]

        self.x = [x_pred[i] + k_gain[i] * innov for i in range(n)]
        if freeze_k:
            self.x[2] = k_saved
        p_new = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                p_new[i][j] = p_pred[i][j] - s_var * k_gain[i] * k_gain[j]
        for i in range(n):
            for j in range(i, n):
                sym = 0.5 * (p_new[i][j] + p_new[j][i])
                p_new[i][j] = sym
                p_new[j][i] = sym
            p_new[i][i] = max(1e-9, p_new[i][i])
        self.p = p_new

        hlc_theor = max(0.5, geometry.hlc_theoretical)
        self.x[1] = max(-10.0, min(50.0, self.x[1]))
        self.x[2] = max(0.5 * hlc_theor, min(2.0 * hlc_theor, self.x[2]))
        self.x[3] = max(-1500.0, min(1500.0, self.x[3]))
        return self.x[0], self.x[1], self.x[2], self.x[3]


@dataclass(frozen=True)
class ThermalComfortResult:
    """ISO 7730 / ASHRAE 55 thermal comfort metrics."""

    t_air_c: float
    t_mass_c: float
    t_window_surface_c: float
    t_mrt_c: float
    t_operative_c: float
    radiant_asymmetry_k: float
    pmv: float
    ppd_pct: float
    comfort_category: str
    clo: float
    radiative_overheating: bool


def calculate_thermal_comfort(
    t_air: float,
    t_mass: float,
    t_out: float,
    rh_in: float,
    u_window: float,
    window_area: float,
    a_mass: float,
    p_solar_incident: float,
    p_solar_direct: float,
    curtains_closed: bool,
    curtain_type: str,
    is_heating: bool,
    air_velocity_ms: float = 0.1,
) -> ThermalComfortResult:
    """Calculate MRT, operative temperature, radiant asymmetry, and ISO 7730 Annex D PMV/PPD."""
    f_rsi = max(0.0, min(1.0, 1.0 - u_window * 0.13))
    t_si_cond = t_out + f_rsi * (t_air - t_out)

    i_inc = (p_solar_incident / max(0.1, window_area)) if window_area > 0.0 else 0.0
    if curtains_closed and curtain_type == "external":
        alpha_surf = 0.02
    elif curtains_closed and curtain_type == "blackout_light":
        alpha_surf = 0.10
    elif curtains_closed and curtain_type == "blackout":
        alpha_surf = 0.24
    elif curtains_closed:
        alpha_surf = 0.16
    else:
        alpha_surf = 0.18
    t_window_si = t_si_cond + (alpha_surf * i_inc / 7.7)

    if window_area > 0.0:
        f_win = min(0.30, max(0.02, window_area / max(1.0, window_area + 0.5 * a_mass)))
    else:
        f_win = 0.0
    t_mrt_base = (1.0 - f_win) * t_mass + f_win * t_window_si
    dt_mrt_sol = min(4.5, 0.004 * max(0.0, p_solar_direct)) if not curtains_closed else 0.0
    t_mrt = t_mrt_base + dt_mrt_sol
    t_op = 0.5 * (t_air + t_mrt)
    rad_asym = t_window_si - t_mass
    radiative_overheating = bool(
        (not is_heating)
        and (p_solar_incident > 50.0)
        and ((rad_asym >= 10.0) or ((t_op - t_air) >= 1.5))
    )

    # ISO 7730 Annex D Fanger PMV / PPD iteration
    clo = 1.0 if is_heating else 0.5
    met = 1.1
    m_wm2 = met * 58.15
    w_wm2 = 0.0
    mw = m_wm2 - w_wm2

    rh_clamped = max(1.0, min(100.0, rh_in))
    pa = (rh_clamped / 100.0) * 610.78 * math.exp((17.27 * t_air) / (t_air + 237.3))
    icl = 0.155 * clo
    fcl = (1.0 + 1.29 * icl) if icl <= 0.078 else (1.05 + 0.645 * icl)
    hcf = 12.1 * math.sqrt(max(0.05, air_velocity_ms))
    taa = t_air + 273.15
    tra = t_mrt + 273.15
    tcla = taa + (35.5 - t_air) / (3.5 * icl + 0.1)
    p1 = icl * fcl
    p2 = p1 * 3.96
    p3 = p1 * 100.0
    p4 = p1 * taa
    p5 = 308.7 - 0.028 * mw + p2 * ((tra / 100.0) ** 4)
    xn = tcla / 100.0
    xf = xn
    hc = hcf
    for _ in range(30):
        xf = 0.5 * (xf + xn)
        hcn = 2.38 * (abs(100.0 * xf - taa) ** 0.25)
        hc = hcf if hcf > hcn else hcn
        xn = (p5 + p4 * hc - p2 * (xf ** 4)) / (100.0 + p3 * hc)
        if abs(xn - xf) <= 1e-4:
            break
    tcl = 100.0 * xn - 273.15

    hl1 = 3.05e-3 * (5733.0 - 6.99 * mw - pa)
    hl2 = 0.42 * (mw - 58.15) if mw > 58.15 else 0.0
    hl3 = 1.7e-5 * m_wm2 * (5867.0 - pa)
    hl4 = 0.0014 * m_wm2 * (34.0 - t_air)
    hl5 = 3.96 * fcl * ((xn ** 4) - ((tra / 100.0) ** 4))
    hl6 = fcl * hc * (tcl - t_air)

    ts = 0.303 * math.exp(-0.036 * m_wm2) + 0.028
    pmv = max(-3.0, min(3.0, ts * (mw - hl1 - hl2 - hl3 - hl4 - hl5 - hl6)))
    ppd = min(100.0, max(5.0, 100.0 - 95.0 * math.exp(-0.03353 * (pmv ** 4) - 0.2179 * (pmv ** 2))))

    if abs(pmv) <= 0.5:
        category = "comfortable"
    elif pmv > 1.5:
        category = "hot"
    elif pmv > 0.5:
        category = "warm"
    elif pmv < -1.5:
        category = "cold"
    else:
        category = "cool"

    return ThermalComfortResult(
        t_air_c=t_air,
        t_mass_c=t_mass,
        t_window_surface_c=t_window_si,
        t_mrt_c=t_mrt,
        t_operative_c=t_op,
        radiant_asymmetry_k=rad_asym,
        pmv=pmv,
        ppd_pct=ppd,
        comfort_category=category,
        clo=clo,
        radiative_overheating=radiative_overheating,
    )


@dataclass(frozen=True)
class PRBCResult:
    """Tariff Predictive Rule-Based Control (PRBC) pre-cooling / pre-heating advice."""

    recommend: bool
    mode: str
    setpoint_offset_c: float
    target_temp_c: float
    tau_hours: float
    reason: str


def evaluate_prbc_precool_preheat(
    hour_local: int,
    t_in: float,
    t_out: float,
    t_target: float,
    p_solar: float,
    is_heating: bool,
    tau_hours: float,
    current_rate: float,
    rate_min_24h: float | None = None,
    rate_max_24h: float | None = None,
) -> PRBCResult:
    """Evaluate rule-based pre-cooling / pre-heating recommendation using room tau and tariff."""
    if tau_hours < 4.0:
        return PRBCResult(
            recommend=False,
            mode="idle",
            setpoint_offset_c=0.0,
            target_temp_c=t_target,
            tau_hours=tau_hours,
            reason="Thermal time constant tau is below 4h; pre-conditioning is not effective.",
        )

    has_tou = (
        rate_min_24h is not None
        and rate_max_24h is not None
        and rate_max_24h > rate_min_24h * 1.15
    )
    is_cheap_rate = bool(has_tou and rate_min_24h is not None and current_rate <= rate_min_24h * 1.10)
    mag = 1.5 if tau_hours >= 10.0 else 1.0

    if is_heating:
        if t_out < t_in - 3.0 and t_in < t_target + mag:
            if is_cheap_rate:
                return PRBCResult(
                    recommend=True,
                    mode="preheat",
                    setpoint_offset_c=mag,
                    target_temp_c=t_target + mag,
                    tau_hours=tau_hours,
                    reason="Off-peak tariff active: pre-heat thermal mass before peak rate.",
                )
            if not has_tou and 4 <= hour_local < 7:
                return PRBCResult(
                    recommend=True,
                    mode="preheat",
                    setpoint_offset_c=mag,
                    target_temp_c=t_target + mag,
                    tau_hours=tau_hours,
                    reason="Early morning window: pre-heat thermal mass before daytime demand.",
                )
    else:
        warm_load = t_out >= 24.0 or p_solar > 100.0 or t_in >= t_target - 0.5
        if warm_load and t_in > t_target - mag:
            if is_cheap_rate:
                return PRBCResult(
                    recommend=True,
                    mode="precool",
                    setpoint_offset_c=-mag,
                    target_temp_c=t_target - mag,
                    tau_hours=tau_hours,
                    reason="Off-peak tariff active: pre-cool thermal mass before peak rate.",
                )
            if not has_tou and 6 <= hour_local < 10 and t_out < t_in + 4.0:
                return PRBCResult(
                    recommend=True,
                    mode="precool",
                    setpoint_offset_c=-mag,
                    target_temp_c=t_target - mag,
                    tau_hours=tau_hours,
                    reason="Cooler morning COP window: pre-cool thermal mass before afternoon heat.",
                )

    return PRBCResult(
        recommend=False,
        mode="idle",
        setpoint_offset_c=0.0,
        target_temp_c=t_target,
        tau_hours=tau_hours,
        reason="No pre-cooling or pre-heating shift recommended right now.",
    )


@dataclass
class ThermodynamicInputs:
    """Dynamic sensor inputs for thermal calculations."""

    t_in: float
    t_out: float
    solar_irradiance: float
    ac_power: float
    t_ac_exit: float | None = None
    rh_in: float = 50.0
    rh_out: float = 60.0
    window_is_open: bool = False
    curtains_closed: bool = False
    curtain_type: str = "roller_gaps"
    wind_speed_ms: float = 0.0
    wind_dir_deg: float = 0.0
    window_azimuth: float = 0.0
    sun_elevation_deg: float = 0.0
    sun_azimuth_deg: float = 180.0
    is_heating: bool = False
    hvac_mode: str = "cooling"
    has_rh_in: bool = False
    has_rh_out: bool = False
    has_t_ac_exit: bool = False
    has_wind_speed: bool = False
    has_wind_dir: bool = False
    has_sun_position: bool = False
    internal_heat_gain: float = 0.0
    t_comfort_target: float = 23.0
    cloud_coverage_pct: float | None = None
    elevation_m: float = 0.0
    glazing_type: str = "standard_double"
    day_of_year: int | None = None
    internal_power_sensor_w: float = 0.0
    has_internal_power_sensor: bool = False
    t_adjacent: float | None = None
    has_t_adjacent: bool = False


@dataclass(frozen=True)
class CondensationMoldResult:
    """ISO 13788 window surface condensation and mold risk evaluation."""

    is_at_risk: bool
    condensation_risk: bool
    mold_risk: bool
    t_surface_c: float
    f_rsi: float
    dew_point_in_c: float
    surface_rh_pct: float
    t_critical_mold_c: float


def calculate_condensation_mold_risk(
    t_in: float,
    t_out: float,
    rh_in: float,
    u_window: float,
    r_si: float = 0.13,
) -> CondensationMoldResult:
    """Evaluate window inner surface condensation and mold risk per EN ISO 13788."""
    f_rsi = max(0.0, min(1.0, 1.0 - u_window * r_si))
    t_surface = t_out + f_rsi * (t_in - t_out)
    dp_in = calculate_dew_point(t_in, rh_in)

    def _p_sat(temp_c: float) -> float:
        return 0.61078 * math.exp((17.27 * temp_c) / (temp_c + 237.3))

    rh_clamped = max(1.0, min(100.0, rh_in))
    p_w = (rh_clamped / 100.0) * _p_sat(t_in)
    p_sat_si = _p_sat(t_surface)
    surface_rh_pct = min(100.0, (p_w / max(1e-6, p_sat_si)) * 100.0)

    p_crit = p_w / 0.80
    gamma = math.log(max(1e-6, p_crit / 0.61078))
    t_crit_mold = (237.3 * gamma) / (17.27 - gamma) if abs(17.27 - gamma) > 1e-6 else dp_in

    condensation_risk = t_surface <= dp_in
    mold_risk = surface_rh_pct >= 80.0
    is_at_risk = condensation_risk or mold_risk

    return CondensationMoldResult(
        is_at_risk=is_at_risk,
        condensation_risk=condensation_risk,
        mold_risk=mold_risk,
        t_surface_c=t_surface,
        f_rsi=f_rsi,
        dew_point_in_c=dp_in,
        surface_rh_pct=surface_rh_pct,
        t_critical_mold_c=t_crit_mold,
    )


@dataclass
class ACPerformanceResult:
    """AC cooling/heating performance metrics."""

    p_cooling: float
    p_cooling_sensible: float
    p_cooling_latent: float
    p_heating: float
    cop: float
    shr: float
    condensation_rate_lh: float
    t_ac_exit: float
    t_ac_exit_calc: float
    delta_t_ac: float
    dew_point_in: float | None
    dew_point_out: float | None
    enthalpy_in_kj_kg: float
    is_heating: bool = False
    enthalpy_out_kj_kg: float = 0.0
    air_density_kg_m3: float = 1.20
    plr: float = 0.0
    plf: float = 1.0
    t_adp_c: float | None = None
    bypass_factor: float = 0.0


@dataclass
class ThermalCalculationResult:
    """Full thermal balance state result."""

    p_env: float
    p_gain: float
    p_wall: float
    p_vent: float
    p_trans: float
    p_solar: float
    p_solar_direct: float
    p_solar_diffuse: float
    solar_aoi_deg: float | None
    solar_cos_aoi: float
    sun_is_direct: bool
    p_cooling: float
    p_cooling_sensible: float
    p_cooling_latent: float
    p_heating: float
    p_hvac_output: float
    p_net: float
    p_net_sensible: float
    cop: float
    time_to_1deg_min: float
    direction: str
    direction_text: str
    hlc_total: float
    hlc_closed: float
    hlc_vent: float
    ventilation_ach: float
    condensation_rate_lh: float
    ac_performance: ACPerformanceResult
    curtain_g_factor: float
    curtain_saved_fraction: float
    is_heating: bool = False
    hvac_mode: str = "cooling"
    t_equilibrium: float = 20.0
    p_required_hvac: float = 0.0
    is_capacity_insufficient: bool = False
    p_loss: float = 0.0
    p_solar_incident: float = 0.0
    p_internal: float = 0.0
    condensation_mold: CondensationMoldResult | None = None
    p_solar_transmitted: float = 0.0
    p_solar_secondary_inward: float = 0.0
    effective_shgc_direct: float = 0.70
    air_density_kg_m3: float = 1.20
    glazing_type: str = "standard_double"
    p_adjacent: float = 0.0
    p_lwr: float = 0.0
    t_sky_c: float | None = None
    q_lwr_surf_wm2: float = 0.0
    infiltration_ach: float = 0.0
    p_internal_baseline: float = 0.0
    p_internal_sensor: float = 0.0
    comfort: ThermalComfortResult | None = None


def calculate_ac_performance(
    inputs: ThermodynamicInputs,
    ac_max_cooling: float,
    ac_airflow_m3h: float,
) -> ACPerformanceResult:
    """Calculate AC cooling/heating output, COP, psychrometrics and sensible/latent split."""
    p_kpa = calculate_atmospheric_pressure_kpa(inputs.elevation_m)
    rho_air = calculate_air_density(inputs.t_in, inputs.rh_in, inputs.elevation_m)
    dew_point_in = calculate_dew_point(inputs.t_in, inputs.rh_in) if inputs.has_rh_in else None
    dew_point_out = calculate_dew_point(inputs.t_out, inputs.rh_out) if inputs.has_rh_out else None
    h_in_kj_kg = calculate_enthalpy(inputs.t_in, inputs.rh_in, p_kpa)
    h_out_kj_kg = calculate_enthalpy(inputs.t_out, inputs.rh_out, p_kpa)
    w_in = calculate_humidity_ratio(inputs.t_in, inputs.rh_in, p_kpa)
    air_mass_flow = rho_air * (ac_airflow_m3h / 3600.0)

    if inputs.ac_power < 20.0:
        return ACPerformanceResult(
            p_cooling=0.0,
            p_cooling_sensible=0.0,
            p_cooling_latent=0.0,
            p_heating=0.0,
            cop=0.0,
            shr=0.0 if not inputs.is_heating else 1.0,
            condensation_rate_lh=0.0,
            t_ac_exit=inputs.t_in,
            t_ac_exit_calc=inputs.t_in,
            delta_t_ac=0.0,
            dew_point_in=dew_point_in,
            dew_point_out=dew_point_out,
            enthalpy_in_kj_kg=h_in_kj_kg,
            is_heating=inputs.is_heating,
            enthalpy_out_kj_kg=h_out_kj_kg,
            air_density_kg_m3=rho_air,
        )

    # Subtract indoor blower / standby electronics overhead before applying compressor COP
    p_compressor = max(0.0, inputs.ac_power - 25.0)

    if inputs.is_heating:
        # Heating mode: Staffell (2012) ASHP curve + inverter PLR modulation + defrost penalty
        cop_base_h = calculate_staffell_heating_cop(inputs.t_in, inputs.t_out)
        ac_max_heating = ac_max_cooling * 1.20
        p_elec_rated_h = max(100.0, ac_max_heating / max(1.2, cop_base_h))
        plr_h = max(0.05, min(1.20, p_compressor / p_elec_rated_h))
        plf_h = calculate_inverter_plr_factor(plr_h)

        frost_factor = 1.0
        if -5.0 <= inputs.t_out <= 5.0 and inputs.rh_out >= 75.0:
            temp_weight = max(0.0, 1.0 - abs(inputs.t_out - 0.5) / 5.5)
            rh_weight = min(1.0, (inputs.rh_out - 75.0) / 25.0)
            frost_factor = 1.0 - 0.18 * temp_weight * rh_weight

        cop_model_h = max(1.2, min(5.8, cop_base_h * plf_h * frost_factor))
        p_heating_model = p_compressor * cop_model_h

        if air_mass_flow > 0:
            delta_h_model = p_heating_model / (1000.0 * air_mass_flow)
            h_exit_model = h_in_kj_kg + delta_h_model
            t_ac_exit_calc = (h_exit_model - (2501.0 * w_in)) / (1.006 + 1.86 * w_in)
            t_ac_exit_calc = max(inputs.t_in, min(60.0, t_ac_exit_calc))
        else:
            t_ac_exit_calc = inputs.t_in

        if inputs.has_t_ac_exit and inputs.t_ac_exit is not None:
            t_ac_exit = inputs.t_ac_exit
            delta_t_ac = max(0.0, t_ac_exit - inputs.t_in)
            # Sensible heating conserves humidity ratio w_in (no moisture added)
            h_exit_measured = 1.006 * t_ac_exit + w_in * (2501.0 + 1.86 * t_ac_exit)
            delta_h = max(0.0, h_exit_measured - h_in_kj_kg)
            p_heating_raw = air_mass_flow * delta_h * 1000.0
        else:
            t_ac_exit = t_ac_exit_calc
            p_heating_raw = p_heating_model
            delta_t_ac = max(0.0, t_ac_exit - inputs.t_in)

        p_heating = min(ac_max_heating, p_heating_raw)
        cop_real = (p_heating / inputs.ac_power) if inputs.ac_power > 0 else 0.0

        return ACPerformanceResult(
            p_cooling=0.0,
            p_cooling_sensible=0.0,
            p_cooling_latent=0.0,
            p_heating=p_heating,
            cop=cop_real,
            shr=1.0,
            condensation_rate_lh=0.0,
            t_ac_exit=t_ac_exit,
            t_ac_exit_calc=t_ac_exit_calc,
            delta_t_ac=delta_t_ac,
            dew_point_in=dew_point_in,
            dew_point_out=dew_point_out,
            enthalpy_in_kj_kg=h_in_kj_kg,
            is_heating=True,
            enthalpy_out_kj_kg=h_out_kj_kg,
            air_density_kg_m3=rho_air,
            plr=plr_h,
            plf=plf_h,
            t_adp_c=None,
            bypass_factor=0.0,
        )

    # Cooling mode: Carnot pinch lift + inverter PLR modulation + dynamic ADP/BF SHR
    t_evap_k = inputs.t_in + 273.15 - 10.0
    delta_t_lift = max(12.0, (inputs.t_out - inputs.t_in) + 20.0)
    cop_carnot = t_evap_k / delta_t_lift
    cop_base_c = max(1.0, min(5.0, cop_carnot * 0.35))
    p_elec_rated_c = max(100.0, ac_max_cooling / max(1.0, cop_base_c))
    plr_c = max(0.05, min(1.20, p_compressor / p_elec_rated_c))
    plf_c = calculate_inverter_plr_factor(plr_c)
    cop_model = max(1.0, min(5.5, cop_base_c * plf_c))
    p_cooling_model = p_compressor * cop_model

    if air_mass_flow > 0:
        delta_h_model = p_cooling_model / (1000.0 * air_mass_flow)
        h_exit_model = h_in_kj_kg - delta_h_model
        t_ac_exit_calc = (h_exit_model - (2501.0 * w_in)) / (1.006 + 1.86 * w_in)
        t_ac_exit_calc = max(4.0, min(inputs.t_in, t_ac_exit_calc))
    else:
        t_ac_exit_calc = inputs.t_in

    if inputs.has_t_ac_exit and inputs.t_ac_exit is not None:
        t_ac_exit = inputs.t_ac_exit
        delta_t_ac = max(0.0, inputs.t_in - t_ac_exit)
        # Cooled discharge air cannot gain moisture and approaches saturation (~95% RH)
        w_exit = min(w_in, calculate_humidity_ratio(t_ac_exit, 95.0, p_kpa))
        h_exit_measured = 1.006 * t_ac_exit + w_exit * (2501.0 + 1.86 * t_ac_exit)
        delta_h = max(0.0, h_in_kj_kg - h_exit_measured)
        p_cooling_raw = air_mass_flow * delta_h * 1000.0
    else:
        delta_h = 0.0
        t_ac_exit = t_ac_exit_calc
        p_cooling_raw = p_cooling_model
        delta_t_ac = max(0.0, inputs.t_in - t_ac_exit)

    p_cooling = min(ac_max_cooling, p_cooling_raw)
    cop_real = (p_cooling / inputs.ac_power) if inputs.ac_power > 0 else 0.0

    # Dynamic Sensible Heat Ratio (ADP / Bypass Factor)
    t_adp_c: float | None = None
    bypass_factor = max(0.08, min(0.28, 0.12 + 0.06 * (ac_airflow_m3h / 400.0)))
    if inputs.has_rh_in:
        shr_adp, t_adp_val, bf_val, t_exit_adp = calculate_coil_adp_shr(
            inputs.t_in, inputs.rh_in, p_cooling, ac_airflow_m3h, rho_air, p_kpa
        )
        t_adp_c = t_adp_val
        bypass_factor = bf_val
        if inputs.has_t_ac_exit and inputs.t_ac_exit is not None:
            dh_sens = (1.006 + 1.86 * w_in) * max(0.0, inputs.t_in - inputs.t_ac_exit)
            shr = max(0.55, min(1.0, dh_sens / max(1e-4, delta_h))) if delta_h > 1e-4 else shr_adp
        else:
            shr = shr_adp
            t_ac_exit_calc = t_exit_adp
            t_ac_exit = t_exit_adp
            delta_t_ac = max(0.0, inputs.t_in - t_ac_exit)
    else:
        shr = 0.85

    p_cooling_sensible = p_cooling * shr
    p_cooling_latent = p_cooling * (1.0 - shr)
    condensation_rate_lh = p_cooling_latent / 627.8  # 1L water = 2260 kJ = 627.8 W·h

    return ACPerformanceResult(
        p_cooling=p_cooling,
        p_cooling_sensible=p_cooling_sensible,
        p_cooling_latent=p_cooling_latent,
        p_heating=0.0,
        cop=cop_real,
        shr=shr,
        condensation_rate_lh=condensation_rate_lh,
        t_ac_exit=t_ac_exit,
        t_ac_exit_calc=t_ac_exit_calc,
        delta_t_ac=delta_t_ac,
        dew_point_in=dew_point_in,
        dew_point_out=dew_point_out,
        enthalpy_in_kj_kg=h_in_kj_kg,
        is_heating=False,
        enthalpy_out_kj_kg=h_out_kj_kg,
        air_density_kg_m3=rho_air,
        plr=plr_c,
        plf=plf_c,
        t_adp_c=t_adp_c,
        bypass_factor=bypass_factor,
    )


def estimate_solar_irradiance(
    sun_elevation_deg: float,
    cloud_coverage_pct: float = 0.0,
    elevation_m: float = 0.0,
    linke_turbidity: float = 3.0,
    day_of_year: int | None = None,
) -> float:
    """Estimate Global Horizontal Solar Irradiance (GHI) in W/m² using Ineichen-Perez clear-sky model and Kasten-Czeplak cloud attenuation."""
    if sun_elevation_deg <= 0.0:
        return 0.0

    sin_elev = math.sin(math.radians(sun_elevation_deg))
    am = 1.0 / max(1e-4, sin_elev + 0.50572 * ((sun_elevation_deg + 6.07995) ** -1.6364))
    am = max(1.0, min(38.0, am))
    am_exp = min(12.0, am)

    h = max(-500.0, min(5000.0, elevation_m))
    fh1 = math.exp(-h / 8000.0)
    fh2 = math.exp(-h / 1250.0)
    cg1 = 5.09e-5 * h + 0.868
    cg2 = 3.92e-5 * h + 0.0387
    tl = max(1.5, min(8.0, linke_turbidity))

    if day_of_year is not None:
        i0 = 1361.0 * (1.0 + 0.033 * math.cos(2.0 * math.pi * day_of_year / 365.0))
    else:
        i0 = 1361.0

    i_clear_sky = (
        cg1
        * i0
        * sin_elev
        * math.exp(-cg2 * am * (fh1 + fh2 * (tl - 1.0)))
        * math.exp(0.01 * (am_exp ** 1.8))
    )
    i_clear_sky = max(0.0, min(i0 * sin_elev, i_clear_sky))

    # Kasten-Czeplak cloud cover attenuation: I = I_clear * (1 - 0.75 * (N/100)^3.4)
    cloud_fraction = max(0.0, min(1.0, cloud_coverage_pct / 100.0))
    attenuation = 1.0 - 0.75 * (cloud_fraction ** 3.4)

    return max(0.0, i_clear_sky * attenuation)


def _perez_vertical_sky_diffuse(
    dhi: float,
    dni: float,
    sun_elevation_deg: float,
    cos_aoi: float,
    i0: float = 1361.0,
) -> float:
    """Calculate diffuse sky irradiance on a vertical surface using Perez (1990) anisotropic model."""
    if dhi <= 1.0 or sun_elevation_deg <= 0.5:
        return 0.5 * max(0.0, dhi)

    zenith_rad = math.radians(90.0 - sun_elevation_deg)
    kappa = 1.041
    z3 = zenith_rad ** 3
    eps = (((dhi + max(0.0, dni)) / dhi) + kappa * z3) / (1.0 + kappa * z3)

    bin_idx = len(_PEREZ_COEFFS) - 1
    for idx, upper in enumerate(_PEREZ_EPS_BINS):
        if eps < upper:
            bin_idx = idx
            break
    f11, f12, f13, f21, f22, f23 = _PEREZ_COEFFS[bin_idx]

    sin_elev = math.sin(math.radians(sun_elevation_deg))
    am = min(38.0, 1.0 / max(1e-4, sin_elev + 0.50572 * ((sun_elevation_deg + 6.07995) ** -1.6364)))
    delta = dhi * am / max(1.0, i0)

    f1 = max(0.0, f11 + f12 * delta + f13 * zenith_rad)
    f2 = f21 + f22 * delta + f23 * zenith_rad
    a = max(0.0, cos_aoi)
    b = max(0.08716, sin_elev)  # cos(85 deg)

    i_sky = dhi * (0.5 * (1.0 - f1) + f1 * (a / b) + f2)
    return max(0.0, min(dhi * 2.5, i_sky))


def calculate_solar_radiation(
    window_area: float,
    solar_irradiance: float,
    curtain_g_factor: float,
    window_azimuth: float,
    sun_elevation_deg: float,
    sun_azimuth_deg: float,
    has_sun_position: bool,
    cloud_coverage_pct: float | None = None,
    glazing_type: str = "standard_double",
    apply_angular_shgc: bool = True,
) -> tuple[float, float, float, float | None, float, bool]:
    """Calculate solar power entering a vertical window decomposing direct beam and anisotropic diffuse radiation."""
    if solar_irradiance <= 0.0 or window_area <= 0.0:
        return 0.0, 0.0, 0.0, None, 0.0, False

    if not has_sun_position:
        p_total = window_area * solar_irradiance * curtain_g_factor
        return p_total, p_total * 0.8, p_total * 0.2, None, 0.0, True

    if sun_elevation_deg <= 0.0:
        # Sun is at or below the horizon (night / twilight)
        return 0.0, 0.0, 0.0, None, 0.0, False

    # 1. Calculate Solar Angle of Incidence (AOI) on a vertical window (tilt beta = 90 deg)
    # cos(theta) = cos(gamma_s) * cos(alpha_s - alpha_w)
    elev_rad = math.radians(sun_elevation_deg)
    azimuth_diff_deg = (sun_azimuth_deg - window_azimuth) % 360.0
    azimuth_diff_rad = math.radians(azimuth_diff_deg)
    cos_aoi = math.cos(elev_rad) * math.cos(azimuth_diff_rad)

    clamped_cos = max(-1.0, min(1.0, cos_aoi))
    solar_aoi_deg = math.degrees(math.acos(clamped_cos))
    sun_is_direct = (cos_aoi > 0.0)

    # 2. Decompose Global Horizontal Irradiance (GHI) into Direct Horizontal and Diffuse Horizontal
    sin_elev = math.sin(elev_rad)
    if sun_elevation_deg < 2.0 or solar_irradiance < 50.0:
        kd = 1.0  # Entirely diffuse under low sun elevation or heavy cloud overcast
    else:
        # Erbs (1982) clearness-index diffuse fraction correlation
        i_ext = 1361.0 * sin_elev
        kt = max(0.0, min(1.0, solar_irradiance / max(1.0, i_ext)))
        if kt <= 0.22:
            kd_erbs = 1.0 - 0.09 * kt
        elif kt <= 0.80:
            kd_erbs = (
                0.9511
                - 0.1604 * kt
                + 4.388 * (kt ** 2)
                - 16.638 * (kt ** 3)
                + 12.336 * (kt ** 4)
            )
        else:
            kd_erbs = 0.165
        kd = max(0.15, min(1.0, kd_erbs))

        if cloud_coverage_pct is not None:
            cloud_frac = max(0.0, min(100.0, cloud_coverage_pct)) / 100.0
            kd_cloud = 0.15 + 0.85 * (cloud_frac ** 2)
            kd = max(kd, min(1.0, kd_cloud))

    i_diffuse_horiz = solar_irradiance * kd
    i_beam_horiz = max(0.0, solar_irradiance - i_diffuse_horiz)

    # 3. Direct Normal Irradiance (DNI) and projection on vertical window
    dni = min(1100.0, i_beam_horiz / max(0.05, sin_elev)) if i_beam_horiz > 0.0 else 0.0
    i_beam_window = dni * cos_aoi if sun_is_direct else 0.0

    # 4. Anisotropic Diffuse Sky (Perez 1990) & Ground-Reflected Irradiance on vertical window
    i_diffuse_sky = _perez_vertical_sky_diffuse(
        dhi=i_diffuse_horiz,
        dni=dni,
        sun_elevation_deg=sun_elevation_deg,
        cos_aoi=cos_aoi,
    )
    i_diffuse_ground = 0.5 * 0.20 * solar_irradiance
    i_diffuse_window = i_diffuse_sky + i_diffuse_ground

    # 5. Angular SHGC modifier (Karlsson & Roos 2000) when calculating transmitted heat
    if apply_angular_shgc:
        glazing_spec = GLAZING_SPECS.get(glazing_type, GLAZING_SPECS["standard_double"])
        ang_dir = (
            calculate_angular_shgc_ratio(solar_aoi_deg, glazing_spec.panes_p, glazing_spec.coating_q)
            if sun_is_direct
            else 0.0
        )
        # Effective hemispherical diffuse incidence angle is 60 deg per ISO 15099
        ang_diff = calculate_angular_shgc_ratio(60.0, glazing_spec.panes_p, glazing_spec.coating_q)
    else:
        ang_dir = 1.0
        ang_diff = 1.0

    p_solar_direct = window_area * i_beam_window * curtain_g_factor * ang_dir
    p_solar_diffuse = window_area * i_diffuse_window * curtain_g_factor * ang_diff
    p_solar_total = p_solar_direct + p_solar_diffuse

    return (
        p_solar_total,
        p_solar_direct,
        p_solar_diffuse,
        solar_aoi_deg,
        cos_aoi,
        sun_is_direct,
    )


def calculate_dynamic_k_factor(
    t_in: float,
    t_out: float,
    p_hvac: float,
    p_solar: float,
    c_total: float,
    dt_dt_c_per_h: float,
    hlc_theoretical: float,
    is_heating: bool = False,
    p_internal: float = 0.0,
) -> tuple[float | None, float, float]:
    """Calculate dynamic instant K-factor (HLC) with thermal inertia storage rate correction.

    Returns:
        tuple of (k_instant, p_storage_w, p_wall_dynamic_w)
        where k_instant is None if preconditions (delta_t, positive flux) are not met.
    """
    delta_t_env = abs(t_out - t_in)
    if delta_t_env < 1.5:
        return None, 0.0, 0.0

    # Rate of energy stored in building thermal mass (W)
    # c_total is in W·h/K, dt_dt is in °C/h -> W·h/K * K/h = W
    p_storage = c_total * dt_dt_c_per_h

    # Unified energy balance valid for active heating, active cooling, and passive drift (p_hvac == 0)
    # C_total * dT/dt = P_wall_signed + P_solar + P_internal + P_hvac_signed
    p_hvac_signed = p_hvac if is_heating else -p_hvac
    p_wall_signed = p_storage - p_solar - p_internal - p_hvac_signed
    p_wall_dynamic = -p_wall_signed if (t_out < t_in) else p_wall_signed

    if p_wall_dynamic <= 0.0:
        return None, p_storage, p_wall_dynamic

    k_raw = p_wall_dynamic / delta_t_env
    min_valid_k = 0.5 * hlc_theoretical
    max_valid_k = 2.0 * hlc_theoretical

    if min_valid_k <= k_raw <= max_valid_k:
        return k_raw, p_storage, p_wall_dynamic

    return None, p_storage, p_wall_dynamic


def calculate_integral_k_factor(
    delta_t_in_k: float,
    int_delta_t_env_kh: float,
    int_p_solar_wh: float,
    int_p_internal_wh: float,
    int_p_hvac_signed_wh: float,
    dt_hours: float,
    c_air: float,
    c_mass: float,
    hlc_theoretical: float,
) -> tuple[float | None, float, float]:
    """Calculate K-factor (HLC) from a trapezoidal integral energy balance over a rolling window.

    Uses time-scaled effective thermal capacity C_eff = C_air + C_mass * clip(dt/4h, 0.05, 1.0)
    so short-to-medium air temperature changes do not falsely excite the entire building mass.
    """
    if dt_hours <= 0.0 or abs(int_delta_t_env_kh / dt_hours) < 1.5:
        return None, 0.0, 0.0

    mass_participation = min(1.0, max(0.05, dt_hours / 4.0))
    c_eff = c_air + c_mass * mass_participation

    e_storage_wh = c_eff * delta_t_in_k
    e_wall_signed_wh = e_storage_wh - int_p_solar_wh - int_p_internal_wh - int_p_hvac_signed_wh
    p_storage_avg = e_storage_wh / dt_hours
    p_wall_avg = abs(e_wall_signed_wh) / dt_hours

    if abs(int_delta_t_env_kh) <= 1e-6:
        return None, p_storage_avg, p_wall_avg

    k_raw = e_wall_signed_wh / int_delta_t_env_kh
    min_valid_k = 0.5 * hlc_theoretical
    max_valid_k = 2.0 * hlc_theoretical

    if k_raw > 0.0 and min_valid_k <= k_raw <= max_valid_k:
        return k_raw, p_storage_avg, p_wall_avg

    return None, p_storage_avg, p_wall_avg


def calculate_equilibrium_temperature(
    t_out: float,
    p_solar: float,
    hlc_total: float,
    p_internal: float = 0.0,
    p_extra: float = 0.0,
) -> float:
    """Calculate passive equilibrium room temperature (°C) without HVAC."""
    effective_hlc = max(0.5, hlc_total)
    return t_out + ((p_solar + p_internal + p_extra) / effective_hlc)


def calculate_required_hvac_power(
    t_target: float,
    t_out: float,
    p_solar: float,
    hlc_total: float,
    is_heating: bool = False,
    p_internal: float = 0.0,
    p_extra: float = 0.0,
) -> float:
    """Calculate required thermal power (W) to maintain target comfort temperature."""
    effective_hlc = max(0.5, hlc_total)
    if is_heating:
        p_req = (effective_hlc * (t_target - t_out)) - p_solar - p_internal - p_extra
    else:
        p_req = (effective_hlc * (t_out - t_target)) + p_solar + p_internal + p_extra
    return max(0.0, p_req)


def calculate_thermal_balance(
    geometry: RoomGeometry,
    inputs: ThermodynamicInputs,
    ac_max_cooling: float,
    ac_airflow_m3h: float,
    active_hlc_closed: float | None = None,
    t_mass_c: float | None = None,
) -> ThermalCalculationResult:
    """Execute full thermodynamics model calculations."""
    hlc_closed = active_hlc_closed if active_hlc_closed is not None else geometry.hlc_theoretical

    # 1. Glazing & Curtain / Shading Factors (ISO 15099 + Kotey & Wright)
    glazing_spec = GLAZING_SPECS.get(inputs.glazing_type, GLAZING_SPECS["standard_double"])
    wind_for_curtain = inputs.wind_speed_ms if inputs.has_wind_speed else 0.0
    curtain_g_factor, curtain_saved_fraction, tau_share, sec_share = calculate_curtain_optical_factors(
        curtain_type=inputs.curtain_type,
        curtains_closed=inputs.curtains_closed,
        g0_window=glazing_spec.g0,
        wind_speed_ms=wind_for_curtain,
    )

    # Solar power entering room with AOI decomposition, Perez transposition & angular SHGC
    (
        p_solar,
        p_solar_direct,
        p_solar_diffuse,
        solar_aoi_deg,
        solar_cos_aoi,
        sun_is_direct,
    ) = calculate_solar_radiation(
        window_area=geometry.window_area,
        solar_irradiance=max(0.0, inputs.solar_irradiance),
        curtain_g_factor=curtain_g_factor,
        window_azimuth=inputs.window_azimuth,
        sun_elevation_deg=inputs.sun_elevation_deg,
        sun_azimuth_deg=inputs.sun_azimuth_deg,
        has_sun_position=inputs.has_sun_position,
        cloud_coverage_pct=inputs.cloud_coverage_pct,
        glazing_type=inputs.glazing_type,
        apply_angular_shgc=True,
    )

    p_solar_incident = calculate_solar_radiation(
        window_area=geometry.window_area,
        solar_irradiance=max(0.0, inputs.solar_irradiance),
        curtain_g_factor=1.0,
        window_azimuth=inputs.window_azimuth,
        sun_elevation_deg=inputs.sun_elevation_deg,
        sun_azimuth_deg=inputs.sun_azimuth_deg,
        has_sun_position=inputs.has_sun_position,
        cloud_coverage_pct=inputs.cloud_coverage_pct,
        glazing_type=inputs.glazing_type,
        apply_angular_shgc=False,
    )[0]

    p_solar_transmitted = p_solar * tau_share
    p_solar_secondary_inward = p_solar * sec_share
    effective_shgc_direct = curtain_g_factor * (
        calculate_angular_shgc_ratio(solar_aoi_deg, glazing_spec.panes_p, glazing_spec.coating_q)
        if (solar_aoi_deg is not None and sun_is_direct)
        else 1.0
    )

    # 2. Ventilation (Larsen & Heiselberg / EN 16798-7) and closed infiltration (AIM-2)
    c_vol_air = calculate_air_volumetric_heat_capacity_wh_m3k(
        inputs.t_in, inputs.rh_in, inputs.elevation_m
    )
    delta_t_abs = abs(inputs.t_out - inputs.t_in)
    if inputs.window_is_open:
        current_ach = calculate_open_window_ach(
            window_area=geometry.window_area,
            ceiling_height=geometry.ceiling_height,
            volume=geometry.volume,
            delta_t_abs=delta_t_abs,
            wind_speed_ms=inputs.wind_speed_ms,
            has_wind_speed=inputs.has_wind_speed,
            wind_dir_deg=inputs.wind_dir_deg,
            has_wind_dir=inputs.has_wind_dir,
            window_azimuth=inputs.window_azimuth,
        )
        infiltration_ach = 0.0
    else:
        infiltration_ach = calculate_closed_infiltration_ach(
            delta_t_abs=delta_t_abs,
            wind_speed_ms=inputs.wind_speed_ms,
            has_wind_speed=inputs.has_wind_speed,
            ceiling_height=geometry.ceiling_height,
            external_walls_fraction=geometry.external_walls_fraction,
        )
        current_ach = infiltration_ach
    hlc_vent = current_ach * geometry.volume * c_vol_air

    hlc_total = hlc_closed + hlc_vent

    # 3. Transmission, adjacent inter-zone transfer, nocturnal LWR, and internal gains
    delta_t = inputs.t_out - inputs.t_in
    p_wall = hlc_closed * delta_t
    p_vent = hlc_vent * delta_t
    p_trans = p_wall + p_vent
    p_internal_baseline = max(0.0, inputs.internal_heat_gain)
    p_internal_sensor = (
        max(0.0, inputs.internal_power_sensor_w)
        if inputs.has_internal_power_sensor
        else 0.0
    )
    p_internal = p_internal_baseline + p_internal_sensor
    p_adjacent = (
        geometry.hlc_adjacent * (inputs.t_adjacent - inputs.t_in)
        if (inputs.has_t_adjacent and inputs.t_adjacent is not None)
        else 0.0
    )
    if inputs.solar_irradiance < 20.0 and inputs.cloud_coverage_pct is not None:
        p_lwr, t_sky_c, q_lwr_surf = calculate_sky_lwr_cooling(
            hlc_closed=hlc_closed,
            t_out=inputs.t_out,
            rh_out=inputs.rh_out,
            cloud_coverage_pct=inputs.cloud_coverage_pct,
            wind_speed_ms=wind_for_curtain,
        )
    else:
        p_lwr = 0.0
        t_sky_c = None
        q_lwr_surf = 0.0
    p_extra = p_adjacent + p_lwr
    p_env = p_trans + p_solar + p_internal + p_extra
    p_gain = p_env
    p_loss = max(0.0, -p_env)

    # 4. AC Cooling/Heating calculations
    ac_perf = calculate_ac_performance(inputs, ac_max_cooling, ac_airflow_m3h)

    # 5. Net Power Balance
    if inputs.is_heating:
        p_hvac_output = ac_perf.p_heating
        p_net = p_env + ac_perf.p_heating
        p_net_sensible = p_env + ac_perf.p_heating
    else:
        p_hvac_output = ac_perf.p_cooling
        p_net = p_env - ac_perf.p_cooling
        p_net_sensible = p_env - ac_perf.p_cooling_sensible

    # 6. Time to 1 deg C change
    if p_net_sensible > 20.0:
        time_to_1deg_min = (geometry.c_total / p_net_sensible) * 60.0
        direction = "heating"
        direction_text = "Heating (+1°C)"
    elif p_net_sensible < -20.0:
        time_to_1deg_min = (geometry.c_total / abs(p_net_sensible)) * 60.0
        direction = "cooling"
        direction_text = "Cooling (-1°C)"
    else:
        time_to_1deg_min = 0.0
        direction = "equilibrium"
        direction_text = "Equilibrium"

    # 7. Advanced analytical metrics
    t_equilibrium = calculate_equilibrium_temperature(
        inputs.t_out, p_solar, hlc_total, p_internal=p_internal, p_extra=p_extra
    )
    t_comfort_target = inputs.t_comfort_target
    p_required_hvac = calculate_required_hvac_power(
        t_target=t_comfort_target,
        t_out=inputs.t_out,
        p_solar=p_solar,
        hlc_total=hlc_total,
        is_heating=inputs.is_heating,
        p_internal=p_internal,
        p_extra=p_extra,
    )

    if inputs.is_heating:
        ac_max_heating = ac_max_cooling * 1.20
        is_capacity_insufficient = p_required_hvac > ac_max_heating
    else:
        is_capacity_insufficient = max(p_gain, p_required_hvac) > ac_max_cooling

    condensation_mold = calculate_condensation_mold_risk(
        t_in=inputs.t_in,
        t_out=inputs.t_out,
        rh_in=inputs.rh_in,
        u_window=geometry.u_window,
    )

    comfort = calculate_thermal_comfort(
        t_air=inputs.t_in,
        t_mass=t_mass_c if t_mass_c is not None else inputs.t_in,
        t_out=inputs.t_out,
        rh_in=inputs.rh_in,
        u_window=geometry.u_window,
        window_area=geometry.window_area,
        a_mass=geometry.a_mass,
        p_solar_incident=p_solar_incident,
        p_solar_direct=p_solar_direct,
        curtains_closed=inputs.curtains_closed,
        curtain_type=inputs.curtain_type,
        is_heating=inputs.is_heating,
    )

    return ThermalCalculationResult(
        p_env=p_env,
        p_gain=p_gain,
        p_wall=p_wall,
        p_vent=p_vent,
        p_trans=p_trans,
        p_solar=p_solar,
        p_solar_direct=p_solar_direct,
        p_solar_diffuse=p_solar_diffuse,
        solar_aoi_deg=solar_aoi_deg,
        solar_cos_aoi=solar_cos_aoi,
        sun_is_direct=sun_is_direct,
        p_cooling=ac_perf.p_cooling,
        p_cooling_sensible=ac_perf.p_cooling_sensible,
        p_cooling_latent=ac_perf.p_cooling_latent,
        p_heating=ac_perf.p_heating,
        p_hvac_output=p_hvac_output,
        p_net=p_net,
        p_net_sensible=p_net_sensible,
        cop=ac_perf.cop,
        time_to_1deg_min=time_to_1deg_min,
        direction=direction,
        direction_text=direction_text,
        hlc_total=hlc_total,
        hlc_closed=hlc_closed,
        hlc_vent=hlc_vent,
        ventilation_ach=current_ach,
        condensation_rate_lh=ac_perf.condensation_rate_lh,
        ac_performance=ac_perf,
        curtain_g_factor=curtain_g_factor,
        curtain_saved_fraction=curtain_saved_fraction,
        is_heating=inputs.is_heating,
        hvac_mode=inputs.hvac_mode,
        t_equilibrium=t_equilibrium,
        p_required_hvac=p_required_hvac,
        is_capacity_insufficient=is_capacity_insufficient,
        p_loss=p_loss,
        p_solar_incident=p_solar_incident,
        p_internal=p_internal,
        condensation_mold=condensation_mold,
        p_solar_transmitted=p_solar_transmitted,
        p_solar_secondary_inward=p_solar_secondary_inward,
        effective_shgc_direct=effective_shgc_direct,
        air_density_kg_m3=ac_perf.air_density_kg_m3,
        glazing_type=inputs.glazing_type,
        p_adjacent=p_adjacent,
        p_lwr=p_lwr,
        t_sky_c=t_sky_c,
        q_lwr_surf_wm2=q_lwr_surf,
        infiltration_ach=infiltration_ach,
        p_internal_baseline=p_internal_baseline,
        p_internal_sensor=p_internal_sensor,
        comfort=comfort,
    )
