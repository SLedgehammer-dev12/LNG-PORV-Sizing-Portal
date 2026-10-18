"""
VLE & Multi-EOS Thermodynamic Engine (Peng-Robinson, SRK, HEOS / GERG-2008, Ideal Gas)
Calculates Real Gas Z-factor, Fugacity Coefficients, Rachford-Rice Two-Phase VLE Flash BOG,
Binary Interaction Parameters (k_ij), and Dynamic Heat Capacity Ratio k_mix(T, P) = Cp(T,P) / Cv(T,P).
"""

import logging
import math

from lng_thermo import COMPONENT_DATA as EOS_COMPONENT_DATA

logger = logging.getLogger(__name__)

R_GAS = 8.3144626 # J/(mol*K)

# Binary Interaction Parameter Matrix k_ij for hydrocarbon/non-hydrocarbon mixtures
_BASE_K_IJ = {
    ('CH4', 'N2'): 0.035,
    ('CH4', 'C2H6'): 0.005,
    ('CH4', 'C3H8'): 0.010,
    ('CH4', 'iC4H10'): 0.013,
    ('CH4', 'nC4H10'): 0.015,
    ('CH4', 'iC5H12'): 0.020,
    ('CH4', 'nC5H12'): 0.020,
    ('CH4', 'nC6H14'): 0.030,
    ('CH4', 'C6plus'): 0.030,
    ('CH4', 'nC7H16'): 0.035,
    ('CH4', 'nC8H18'): 0.040,
    ('CH4', 'CO2'): 0.095,
    ('CH4', 'H2S'): 0.080,
    ('CH4', 'H2'): 0.160,
    ('CH4', 'He'): 0.180,
    ('N2', 'C2H6'): 0.060,
    ('N2', 'C3H8'): 0.080,
    ('N2', 'iC4H10'): 0.085,
    ('N2', 'nC4H10'): 0.090,
    ('N2', 'iC5H12'): 0.095,
    ('N2', 'nC5H12'): 0.100,
    ('N2', 'nC6H14'): 0.110,
    ('N2', 'C6plus'): 0.110,
    ('N2', 'CO2'): -0.017,
    ('N2', 'H2S'): 0.176,
    ('CO2', 'C2H6'): 0.130,
    ('CO2', 'C3H8'): 0.125,
    ('CO2', 'iC4H10'): 0.120,
    ('CO2', 'nC4H10'): 0.120,
    ('CO2', 'iC5H12'): 0.115,
    ('CO2', 'nC5H12'): 0.115,
    ('CO2', 'nC6H14'): 0.115,
    ('CO2', 'C6plus'): 0.115,
    ('CO2', 'H2S'): 0.097,
    ('C2H6', 'C3H8'): 0.005,
    ('C2H6', 'iC4H10'): 0.008,
    ('C2H6', 'nC4H10'): 0.008,
    ('C2H6', 'iC5H12'): 0.010,
    ('C2H6', 'nC5H12'): 0.010,
    ('C2H6', 'nC6H14'): 0.015,
    ('C2H6', 'C6plus'): 0.015,
    ('C2H6', 'H2S'): 0.085,
    ('C3H8', 'iC4H10'): 0.003,
    ('C3H8', 'nC4H10'): 0.003,
    ('C3H8', 'iC5H12'): 0.005,
    ('C3H8', 'nC5H12'): 0.005,
    ('C3H8', 'nC6H14'): 0.010,
    ('C3H8', 'C6plus'): 0.010,
    ('C3H8', 'H2S'): 0.080,
    ('iC4H10', 'nC4H10'): 0.001,
    ('iC4H10', 'iC5H12'): 0.002,
    ('iC4H10', 'nC5H12'): 0.002,
    ('iC4H10', 'nC6H14'): 0.005,
    ('iC4H10', 'C6plus'): 0.005,
    ('iC4H10', 'H2S'): 0.070,
    ('nC4H10', 'iC5H12'): 0.002,
    ('nC4H10', 'nC5H12'): 0.002,
    ('nC4H10', 'nC6H14'): 0.005,
    ('nC4H10', 'C6plus'): 0.005,
    ('nC4H10', 'H2S'): 0.070,
}
BINARY_INTERACTION_K_IJ = {}
for (c1, c2), val in _BASE_K_IJ.items():
    BINARY_INTERACTION_K_IJ[(c1, c2)] = val
    BINARY_INTERACTION_K_IJ[(c2, c1)] = val


# CoolProp Fluid Name Mapping for HEOS (GERG-2008) Helmholtz Energy EOS
COOLPROP_FLUID_NAMES = {
    'CH4': 'Methane',
    'C2H6': 'Ethane',
    'C3H8': 'Propane',
    'iC4H10': 'Isobutane',
    'nC4H10': 'n-Butane',
    'iC5H12': 'Isopentane',
    'nC5H12': 'n-Pentane',
    'C6plus': 'n-Hexane',
    'nC6H14': 'n-Hexane',
    'nC7H16': 'n-Heptane',
    'nC8H18': 'n-Octane',
    'N2': 'Nitrogen',
    'CO2': 'CarbonDioxide',
    'H2S': 'HydrogenSulfide',
    'H2': 'Hydrogen',
    'He': 'Helium',
    'O2': 'Oxygen',
    'Ar': 'Argon',
    'H2O': 'Water',
    'CO': 'CarbonMonoxide',
    'Air': 'Air'
}

# Cached CoolProp ideal-gas Cp lookups (component, T rounded to 0.01 K)
_IDEAL_CP_CACHE = {}


def _coolprop_ideal_cp(comp: str, temperature_k: float) -> float:
    """
    Ideal-gas isobaric heat capacity Cp0(T) in J/(mol*K) from CoolProp reference-EOS
    ideal-gas curves. Returns None when the fluid/temperature is unavailable.
    """
    fluid = COOLPROP_FLUID_NAMES.get(comp)
    if not fluid:
        return None
    key = (fluid, round(temperature_k, 2))
    if key in _IDEAL_CP_CACHE:
        return _IDEAL_CP_CACHE[key]
    value = None
    try:
        import CoolProp.CoolProp as CP
        cp0 = float(CP.PropsSI('Cp0molar', 'T', temperature_k, 'P', 101325.0, fluid))
        if math.isfinite(cp0) and cp0 > 0.0:
            value = cp0
    except Exception:
        value = None
    _IDEAL_CP_CACHE[key] = value
    return value

def get_k_ij(comp_i: str, comp_j: str) -> float:
    if comp_i == comp_j:
        return 0.0
    val = BINARY_INTERACTION_K_IJ.get((comp_i, comp_j))
    if val is not None:
        return val
    return BINARY_INTERACTION_K_IJ.get((comp_j, comp_i), 0.0)

def calculate_cp_ideal_component(comp: str, temperature_k: float) -> float:
    """
    Calculates component ideal gas isobaric heat capacity Cp_ideal(T) in J/(mol*K).

    Primary source: CoolProp reference-EOS ideal-gas curve (Cp0molar), which is
    validated over the full cryogenic LNG range. The Reid/Aly-Lee polynomial is
    only a fallback because it extrapolates poorly below ~200 K (e.g. it
    under-predicts methane Cp0 at 118 K by ~23%).
    """
    T = max(50.0, temperature_k)

    cp0 = _coolprop_ideal_cp(comp, T)
    if cp0 is not None:
        return cp0

    if T < 150.0:
        logger.debug(f"Temperature {T:.2f} K < 150 K: Aly-Lee Cp polynomial fallback for {comp}.")

    data = EOS_COMPONENT_DATA.get(comp, EOS_COMPONENT_DATA['CH4'])
    coeffs = data['cp_coeffs']

    # Cp_ideal = A + B*T + C*T^2 + D*T^3
    cp = coeffs[0] + coeffs[1] * T + coeffs[2] * (T**2) + coeffs[3] * (T**3)
    return max(15.0, cp)

def solve_cubic_z(A: float, B: float, eos: str = 'PR') -> tuple:
    """
    Solves the Cubic Equation of State for Z (Compressibility Factor).
    PR 1976: Z^3 - (1-B)*Z^2 + (A - 2B - 3B^2)*Z - (AB - B^2 - B^3) = 0
    SRK:     Z^3 - Z^2 + (A - B - B^2)*Z - AB = 0

    Returns (Z_gas, Z_liquid)
    """
    if eos.upper() == 'SRK':
        a2 = -1.0
        a1 = A - B - (B**2)
        a0 = -A * B
    else: # PR 1976
        a2 = -(1.0 - B)
        a1 = A - 2.0 * B - 3.0 * (B**2)
        a0 = -(A * B - (B**2) - (B**3))

    # Solve Cubic polynomial via Cardan's analytical method
    p = a1 - (a2**2) / 3.0
    q = (2.0 * (a2**3)) / 27.0 - (a2 * a1) / 3.0 + a0
    discriminant = (q**2) / 4.0 + (p**3) / 27.0

    roots = []
    if discriminant < 0:
        # Three real roots
        r = math.sqrt(- (p**3) / 27.0)
        phi = math.acos(max(-1.0, min(1.0, -q / (2.0 * r))))
        r_13 = math.pow(r, 1/3)

        y1 = 2.0 * r_13 * math.cos(phi / 3.0)
        y2 = 2.0 * r_13 * math.cos((phi + 2.0 * math.pi) / 3.0)
        y3 = 2.0 * r_13 * math.cos((phi + 4.0 * math.pi) / 3.0)

        roots = [y1 - a2 / 3.0, y2 - a2 / 3.0, y3 - a2 / 3.0]
    else:
        # One real root
        u_arg = -q / 2.0 + math.sqrt(max(0.0, discriminant))
        v_arg = -q / 2.0 - math.sqrt(max(0.0, discriminant))
        u = math.pow(u_arg, 1/3) if u_arg >= 0 else -math.pow(abs(u_arg), 1/3)
        v = math.pow(v_arg, 1/3) if v_arg >= 0 else -math.pow(abs(v_arg), 1/3)
        r1 = u + v - a2 / 3.0
        roots = [r1]

    valid_roots = [r for r in roots if math.isfinite(r) and r > B]
    if not valid_roots:
        valid_roots = [max(1e-3, B + 1e-3)]

    Z_gas = max(valid_roots)
    Z_liquid = min(valid_roots)
    return Z_gas, Z_liquid

def calculate_fugacity_coefficients(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR',
    phase: str = 'gas'
) -> dict:
    """
    Calculates analytical component fugacity coefficients phi_i(T, P, x/y)
    for Peng-Robinson or SRK EOS.
    """
    total_pct = sum(composition_mol.values())
    if total_pct <= 0:
        total_pct = 100.0
    x = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not x:
        x = {'CH4': 1.0}

    P_Pa = pressure_kPa_a * 1000.0
    T = max(30.0, temperature_k)

    a_i = {}
    b_i = {}
    for c in x:
        data = EOS_COMPONENT_DATA[c]
        Tc, Pc, w = data['Tc'], data['Pc'], data['omega']
        Tr = T / Tc
        if eos.upper() == 'SRK':
            m = 0.480 + 1.574 * w - 0.176 * (w**2)
            alpha = (1.0 + m * (1.0 - math.sqrt(Tr)))**2
            a_i[c] = 0.42748 * ((R_GAS * Tc)**2) / (Pc * 1e5) * alpha
            b_i[c] = 0.08664 * (R_GAS * Tc) / (Pc * 1e5)
        else: # PR
            m = 0.37464 + 1.54226 * w - 0.26992 * (w**2)
            alpha = (1.0 + m * (1.0 - math.sqrt(Tr)))**2
            a_i[c] = 0.45724 * ((R_GAS * Tc)**2) / (Pc * 1e5) * alpha
            b_i[c] = 0.07780 * (R_GAS * Tc) / (Pc * 1e5)

    a_mix = 0.0
    b_mix = sum(x[c] * b_i[c] for c in x)
    comp_list = list(x.keys())

    bar_a_i = {c: 0.0 for c in comp_list}
    for i in range(len(comp_list)):
        c_i = comp_list[i]
        for j in range(len(comp_list)):
            c_j = comp_list[j]
            k_ij = get_k_ij(c_i, c_j)
            a_ij = math.sqrt(a_i[c_i] * a_i[c_j]) * (1.0 - k_ij)
            a_mix += x[c_i] * x[c_j] * a_ij
            bar_a_i[c_i] += x[c_j] * a_ij

    A = (a_mix * P_Pa) / ((R_GAS * T)**2)
    B = (b_mix * P_Pa) / (R_GAS * T)

    Z_gas, Z_liquid = solve_cubic_z(A, B, eos=eos)
    Z = Z_gas if phase.lower() in ('gas', 'vapor') else Z_liquid
    Z = max(B + 1e-4, Z)

    phi = {}
    for c in comp_list:
        bi_bm = b_i[c] / b_mix if b_mix > 0 else 1.0
        ai_am = (2.0 * bar_a_i[c]) / a_mix if a_mix > 0 else 1.0

        term1 = bi_bm * (Z - 1.0)
        term2 = -math.log(Z - B)

        if eos.upper() == 'SRK':
            term3 = -(A / B) * (ai_am - bi_bm) * math.log(1.0 + B / Z)
        else: # PR
            sqrt2 = math.sqrt(2.0)
            log_arg = (Z + (1.0 + sqrt2) * B) / max(1e-6, Z + (1.0 - sqrt2) * B)
            term3 = -(A / (2.0 * sqrt2 * B)) * (ai_am - bi_bm) * math.log(max(1e-6, log_arg))

        ln_phi = term1 + term2 + term3
        phi[c] = math.exp(max(-50.0, min(50.0, ln_phi)))

    return phi

def calculate_eos_mixture_properties(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR'
) -> dict:
    """
    Calculates thermodynamic properties (Z_gas, Z_liquid, dynamic Cp/Cv ratio k_mix(T,P), density)
    using Peng-Robinson (PR), Soave-Redlich-Kwong (SRK), or Ideal Gas model.
    Includes Binary Interaction Parameters (k_ij) and exact EOS Cp-Cv thermodynamic derivative.
    """
    total_pct = sum(composition_mol.values())
    if total_pct <= 0:
        total_pct = 100.0
    x = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not x:
        x = {'CH4': 1.0}

    P_Pa = pressure_kPa_a * 1000.0
    T = max(30.0, temperature_k)
    M_mix = sum(x[c] * EOS_COMPONENT_DATA[c]['M'] for c in x)
    Cp_ideal = sum(x[c] * calculate_cp_ideal_component(c, T) for c in x)
    Cv_ideal = Cp_ideal - R_GAS
    k_ideal = max(1.05, min(1.67, Cp_ideal / max(1e-6, Cv_ideal)))

    heos_fallback = False
    if eos.upper() in ('HEOS', 'GERG2008'):
        try:
            import CoolProp.CoolProp as CP
            fluid_parts = [f"{COOLPROP_FLUID_NAMES[c]}[{pct:.6f}]" for c, pct in x.items() if c in COOLPROP_FLUID_NAMES]
            if fluid_parts:
                fluid_str = "HEOS::" + "&".join(fluid_parts)
                Z_gas = CP.PropsSI('Z', 'T', T, 'P', P_Pa, fluid_str)
                cp_molar = CP.PropsSI('Cpmolar', 'T', T, 'P', P_Pa, fluid_str)
                cv_molar = CP.PropsSI('Cvmolar', 'T', T, 'P', P_Pa, fluid_str)
                k_mix = max(1.05, min(1.67, cp_molar / max(1e-6, cv_molar)))
                rho_v = CP.PropsSI('D', 'T', T, 'P', P_Pa, fluid_str)
                M_coolprop = CP.PropsSI('molar_mass', 'T', T, 'P', P_Pa, fluid_str) * 1000.0
                # Sanity guard: vapor density must be physical (< 50 kg/m3 for relief gas)
                # and Z must be in vapor region. Otherwise CoolProp converged to liquid/unphysical state.
                if not (0.5 <= Z_gas <= 1.2) or rho_v > 50.0 or not math.isfinite(rho_v):
                    raise ValueError(f"CoolProp returned non-vapor root: Z={Z_gas:.3f}, rho={rho_v:.1f} kg/m3")
                return {
                    'Z_gas': float(Z_gas), 'Z_liquid': float(Z_gas), 'k_mix': float(k_mix),
                    'k_ideal': float(k_ideal),
                    'Cp_ideal': float(Cp_ideal), 'Cp_real': float(cp_molar / M_coolprop * 1000.0), 'Cv_real': float(cv_molar / M_coolprop * 1000.0),
                    'M_mix': float(M_mix), 'rho_v_kg_m3': float(rho_v), 'A': 0.0, 'B': 0.0, 'eos_name': 'HEOS (GERG-2008)',
                    'fallback_used': False
                }
        except Exception as err:
            logger.warning(f"CoolProp HEOS calculation error, falling back to PR: {err}")
            heos_fallback = True

    if eos.upper() == 'IDEAL':
        Z_gas = 1.0
        Z_liquid = 1.0
        Cv_real = Cp_ideal - R_GAS
        Cp_real = Cp_ideal
        k_mix = max(1.05, min(1.67, Cp_real / Cv_real))
        rho_v = (P_Pa * (M_mix / 1000.0)) / (R_GAS * T)
        return {
            'Z_gas': 1.0, 'Z_liquid': 1.0, 'k_mix': float(k_mix),
            'k_ideal': float(k_ideal),
            'Cp_ideal': float(Cp_ideal), 'Cp_real': float(Cp_real), 'Cv_real': float(Cv_real),
            'M_mix': float(M_mix), 'rho_v_kg_m3': float(rho_v), 'A': 0.0, 'B': 0.0,
            'eos_name': 'IDEAL', 'fallback_used': False
        }

    a_i = {}
    b_i = {}
    m_i = {}
    da_dT_i = {}
    d2a_dT2_i = {}

    for c in x:
        data = EOS_COMPONENT_DATA[c]
        Tc, Pc, w = data['Tc'], data['Pc'], data['omega']
        Tr = T / Tc

        if eos.upper() == 'SRK':
            m = 0.480 + 1.574 * w - 0.176 * (w**2)
            a0 = 0.42748 * ((R_GAS * Tc)**2) / (Pc * 1e5)
            b0 = 0.08664 * (R_GAS * Tc) / (Pc * 1e5)
        else: # PR 1976
            m = 0.37464 + 1.54226 * w - 0.26992 * (w**2)
            a0 = 0.45724 * ((R_GAS * Tc)**2) / (Pc * 1e5)
            b0 = 0.07780 * (R_GAS * Tc) / (Pc * 1e5)

        alpha = (1.0 + m * (1.0 - math.sqrt(Tr)))**2
        a_i[c] = a0 * alpha
        b_i[c] = b0
        m_i[c] = m

        # Exact alpha(T) first and second temperature derivatives
        sqrt_alpha = math.sqrt(alpha)
        da_dT_i[c] = -a0 * m * sqrt_alpha / math.sqrt(T * Tc)
        d2a_dT2_i[c] = a0 * m * (1.0 + m) / (2.0 * T * math.sqrt(T * Tc))

    a_mix = 0.0
    da_dT_mix = 0.0
    d2a_dT2_mix = 0.0
    b_mix = sum(x[c] * b_i[c] for c in x)

    comp_list = list(x.keys())
    for i in range(len(comp_list)):
        c_i = comp_list[i]
        for j in range(len(comp_list)):
            c_j = comp_list[j]
            k_ij = get_k_ij(c_i, c_j)
            a_ij = math.sqrt(a_i[c_i] * a_i[c_j]) * (1.0 - k_ij)
            a_mix += x[c_i] * x[c_j] * a_ij

            if a_i[c_i] > 0 and a_i[c_j] > 0:
                da_ij = 0.5 * (da_dT_i[c_i] * math.sqrt(a_i[c_j] / a_i[c_i]) + da_dT_i[c_j] * math.sqrt(a_i[c_i] / a_i[c_j])) * (1.0 - k_ij)
                da_dT_mix += x[c_i] * x[c_j] * da_ij

                d2a_ij = 0.5 * (d2a_dT2_i[c_i] * math.sqrt(a_i[c_j] / a_i[c_i]) + d2a_dT2_i[c_j] * math.sqrt(a_i[c_i] / a_i[c_j])) * (1.0 - k_ij)
                d2a_dT2_mix += x[c_i] * x[c_j] * d2a_ij

    A = (a_mix * P_Pa) / ((R_GAS * T)**2)
    B = (b_mix * P_Pa) / (R_GAS * T)

    Z_gas, Z_liquid = solve_cubic_z(A, B, eos=eos)

    # Real-gas Cv residual from the EOS second temperature derivative (Poling et al. 2001)
    if eos.upper() == 'SRK':
        Cv_res = (T * d2a_dT2_mix / b_mix) * math.log(1.0 + B / Z_gas) if Z_gas > B else 0.0
    else:  # PR
        sqrt2 = math.sqrt(2.0)
        log_term = math.log((Z_gas + (1.0 + sqrt2) * B) / max(1e-6, Z_gas + (1.0 - sqrt2) * B))
        Cv_res = (T * d2a_dT2_mix / (2.0 * sqrt2 * b_mix)) * log_term if Z_gas > B else 0.0

    Cv_real = max(R_GAS * 0.1, Cv_ideal + max(0.0, Cv_res))

    # Exact thermodynamic relation: Cp - Cv = -T * (dP/dT)_V^2 / (dP/dV)_T
    v_molar = max(1e-8, Z_gas * R_GAS * T / P_Pa)
    v_b = max(1e-10, v_molar - b_mix)

    if eos.upper() == 'SRK':
        denom_a = v_molar * (v_molar + b_mix)
        dP_dT_V = (R_GAS / v_b) - (da_dT_mix / denom_a)
        dP_dV_T = -(R_GAS * T) / (v_b ** 2) + (a_mix * (2.0 * v_molar + b_mix)) / (denom_a ** 2)
    else:  # PR 1976
        denom_a = v_molar ** 2 + 2.0 * b_mix * v_molar - b_mix ** 2
        dP_dT_V = (R_GAS / v_b) - (da_dT_mix / max(1e-12, denom_a))
        dP_dV_T = -(R_GAS * T) / (v_b ** 2) + (a_mix * (2.0 * v_molar + 2.0 * b_mix)) / (max(1e-12, denom_a) ** 2)

    if dP_dV_T < -1e-9:
        cp_minus_cv = -T * (dP_dT_V ** 2) / dP_dV_T
    else:
        cp_minus_cv = R_GAS
    cp_minus_cv = max(0.5 * R_GAS, min(5.0 * R_GAS, cp_minus_cv))

    Cp_real = Cv_real + cp_minus_cv
    k_mix = max(1.05, min(1.67, Cp_real / Cv_real))

    rho_v = (P_Pa * (M_mix / 1000.0)) / (Z_gas * R_GAS * T)

    return {
        'Z_gas': float(Z_gas),
        'Z_liquid': float(Z_liquid),
        'k_mix': float(k_mix),
        'k_ideal': float(k_ideal),
        'Cp_ideal': float(Cp_ideal),
        'Cp_real': float(Cp_real),
        'Cv_real': float(Cv_real),
        'M_mix': float(M_mix),
        'rho_v_kg_m3': float(rho_v),
        'A': float(A),
        'B': float(B),
        'eos_name': 'PR (HEOS fallback)' if heos_fallback else eos.upper(),
        'fallback_used': heos_fallback
    }

def calculate_two_phase_vle_flash(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR'
) -> dict:
    """
    Rachford-Rice VLE Flash Solver with EOS Fugacity Coupling (K_i = phi_i^L / phi_i^V).
    Features robust Bisection-bounded Newton-Raphson solver and exact bubble-point vapor composition.
    """
    total_pct = sum(composition_mol.values())
    if total_pct <= 0:
        total_pct = 100.0
    z = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not z:
        z = {'CH4': 1.0}

    P_bar = pressure_kPa_a / 100.0
    T = max(30.0, temperature_k)

    # 1. Initial K-values from Wilson Correlation (clamped away from 0 to keep
    #    the Rachford-Rice denominators finite at extreme temperatures)
    K = {}
    for c in z:
        data = EOS_COMPONENT_DATA[c]
        P_ci, T_ci, w_i = data['Pc'], data['Tc'], data['omega']
        K[c] = max(1e-12, (P_ci / P_bar) * math.exp(5.37 * (1.0 + w_i) * (1.0 - T_ci / T)))

    def rachford_rice(v_frac):
        return sum((z[c] * (K[c] - 1.0)) / max(1e-14, 1.0 + v_frac * (K[c] - 1.0)) for c in z)

    def rachford_rice_deriv(v_frac):
        return -sum((z[c] * ((K[c] - 1.0)**2)) / (max(1e-14, 1.0 + v_frac * (K[c] - 1.0))**2) for c in z)

    # 2. Outer Loop: EOS Fugacity Coupling Iteration
    v_frac = 0.05
    max_outer = 30 if eos.upper() in ('PR', 'SRK') else 1
    converged = (max_outer == 1)
    iterations = 0

    for outer_step in range(max_outer):
        iterations = outer_step + 1
        # Phase check only on first iteration (Wilson K-values)
        if outer_step == 0:
            f_min = rachford_rice(0.0)
            f_max = rachford_rice(1.0)
            if f_min <= 0:
                v_frac = 0.0
            elif f_max >= 0:
                v_frac = 1.0
            else:
                v_frac = max(0.001, min(0.999, v_frac))
        elif v_frac <= 0.0 or v_frac >= 1.0:
            converged = True
            break

        if 0.0 < v_frac < 1.0:
            # Fast Bisection-bounded Newton-Raphson Solver
            v_low = 0.0
            v_high = 1.0

            for _ in range(30):
                f_val = rachford_rice(v_frac)
                if abs(f_val) < 1e-7:
                    break

                if f_val > 0:
                    v_low = v_frac
                else:
                    v_high = v_frac

                df_val = rachford_rice_deriv(v_frac)
                if abs(df_val) > 1e-12:
                    v_next = v_frac - f_val / df_val
                    if v_low < v_next < v_high:
                        v_frac = v_next
                    else:
                        v_frac = 0.5 * (v_low + v_high)
                else:
                    v_frac = 0.5 * (v_low + v_high)

        # Calculate physical phase compositions x_i and y_i
        x_liq = {}
        y_vap = {}

        if v_frac <= 1e-6: # Subcooled liquid (v_frac = 0)
            v_frac = 0.0
            x_liq = dict(z)
            # Bubble-point vapor composition: y_i = K_i * z_i / sum(K_j * z_j)
            denom_bp = sum(K[c] * z[c] for c in z)
            y_vap = {c: (K[c] * z[c]) / max(1e-8, denom_bp) for c in z}
        elif v_frac >= 1.0 - 1e-6: # Superheated vapor (v_frac = 1)
            v_frac = 1.0
            y_vap = dict(z)
            # Dew-point liquid composition: x_i = (z_i / K_i) / sum(z_j / K_j)
            denom_dp = sum(z[c] / max(1e-8, K[c]) for c in z)
            x_liq = {c: (z[c] / max(1e-8, K[c])) / max(1e-8, denom_dp) for c in z}
        else: # Two-phase VLE region (0 < v_frac < 1)
            for c in z:
                denom = 1.0 + v_frac * (K[c] - 1.0)
                x_liq[c] = max(1e-8, z[c] / denom)
                y_vap[c] = max(1e-8, (z[c] * K[c]) / denom)

            sum_x = sum(x_liq.values())
            sum_y = sum(y_vap.values())
            x_liq = {c: val / sum_x for c, val in x_liq.items()}
            y_vap = {c: val / sum_y for c, val in y_vap.items()}

        if eos.upper() not in ('PR', 'SRK') or (v_frac <= 0.0 or v_frac >= 1.0) and outer_step > 0:
            break

        # Calculate EOS liquid and vapor fugacity coefficients
        phi_L = calculate_fugacity_coefficients(x_liq, T, pressure_kPa_a, eos=eos, phase='liquid')
        phi_V = calculate_fugacity_coefficients(y_vap, T, pressure_kPa_a, eos=eos, phase='vapor')

        # Update K_i = phi_L / phi_V with undamped diff_K tracking
        diff_K = 0.0
        for c in z:
            K_new = phi_L[c] / max(1e-6, phi_V[c])
            diff_K += abs(K_new - K[c]) # Actual undamped difference
            K[c] = 0.5 * K[c] + 0.5 * K_new # Damped update for stability

        if diff_K < 1e-4:
            converged = True
            break

    vap_props = calculate_eos_mixture_properties(y_vap, T, pressure_kPa_a, eos=eos)

    return {
        'v_frac_VF': float(v_frac),
        'flash_pct': float(v_frac * 100.0),
        'y_vapor': y_vap,
        'x_liquid': x_liq,
        'K_values': K,
        'Z_gas': vap_props['Z_gas'],
        'k_mix': vap_props['k_mix'],
        'k_ideal': float(vap_props.get('k_ideal', vap_props['k_mix'])),
        'rho_v_kg_m3': vap_props['rho_v_kg_m3'],
        'M_vapor_g_mol': vap_props['M_mix'],
        'eos_used': eos.upper(),
        'phase_split_model': 'eos_fugacity' if eos.upper() in ('PR', 'SRK') else 'wilson_initial',
        'property_model': vap_props.get('eos_name', eos.upper()),
        'fallback_used': bool(vap_props.get('fallback_used', False)),
        'converged': bool(converged),
        'iterations': int(iterations)
    }


def calculate_h_ideal_component(comp: str, temperature_k: float, t_ref_k: float = 90.0) -> float:
    """
    Component ideal gas enthalpy int(Cp_ideal_i dT, t_ref, T) in J/mol.
    Evaluated using Simpson's rule over calculate_cp_ideal_component (CoolProp Cp0molar with Aly-Lee fallback).
    """
    T = max(30.0, float(temperature_k))
    t_ref = 90.0 if t_ref_k <= 0.0 else max(30.0, float(t_ref_k))
    if abs(T - t_ref) < 1e-6:
        return 0.0

    # 4 intervals (5 points) composite Simpson quadrature
    # Exact for cubic polynomials (Aly-Lee), <0.001% error for CoolProp Cp0
    h_step = (T - t_ref) / 4.0
    w = (1.0, 4.0, 2.0, 4.0, 1.0)
    return (h_step / 3.0) * sum(w[i] * calculate_cp_ideal_component(comp, t_ref + i * h_step) for i in range(5))


def calculate_h_ideal_mixture(composition_mol: dict, temperature_k: float, t_ref_k: float = 90.0) -> float:
    """
    Ideal gas mixture enthalpy h_ideal(T) in J/mol relative to T_ref.
    h_ideal = sum(x_i * int(Cp_ideal_i dT, T_ref, T))
    Cp_ideal_i(T) evaluated via calculate_cp_ideal_component (CoolProp Cp0molar with Aly-Lee fallback).
    """
    T = max(30.0, temperature_k)
    t_ref = 90.0 if t_ref_k <= 0.0 else max(30.0, float(t_ref_k))
    total_pct = sum(composition_mol.values()) or 100.0
    x = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not x:
        x = {'CH4': 1.0}

    return sum(frac * calculate_h_ideal_component(c, T, t_ref) for c, frac in x.items())


def calculate_h_total_mixture(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR',
    phase: str = 'vapor',
    _isenthalpic_consistent: bool = False
) -> float:
    """
    Total molar enthalpy h_total(T,P) in J/mol for a mixture.
    PR/SRK:  h_total = h_ideal + h_residual
    HEOS:    h_total from CoolProp PropsSI('Hmolar') (different ref state!)
    IDEAL:   h_total = h_ideal

    When _isenthalpic_consistent=True and eos is HEOS or IDEAL,
    falls back to PR for enthalpy to keep reference state consistent
    with the isenthalpic flash bisection (which uses PR/SRK internally).
    """
    total_pct = sum(composition_mol.values())
    if total_pct <= 0:
        total_pct = 100.0
    x = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not x:
        x = {'CH4': 1.0}

    P_Pa = pressure_kPa_a * 1000.0
    T = max(30.0, temperature_k)

    # For isenthalpic flash consistency: HEOS/IDEAL fall back to PR for enthalpy
    # to avoid CoolProp vs PR reference state mismatch
    if _isenthalpic_consistent and eos.upper() in ('HEOS', 'GERG2008', 'IDEAL'):
        return calculate_h_total_mixture(x, T, pressure_kPa_a, eos='PR', phase=phase)

    if eos.upper() in ('HEOS', 'GERG2008'):
        try:
            import CoolProp.CoolProp as CP
            fluid_parts = [f"{COOLPROP_FLUID_NAMES[c]}[{pct:.6f}]" for c, pct in x.items() if c in COOLPROP_FLUID_NAMES]
            if fluid_parts:
                fluid_str = "HEOS::" + "&".join(fluid_parts)
                h_total = CP.PropsSI('Hmolar', 'T', T, 'P', P_Pa, fluid_str)
                return float(h_total)
        except Exception as err:
            logger.debug(f"CoolProp HEOS enthalpy error at T={T:.2f}K, falling back to PR: {err}")

    h_ideal = calculate_h_ideal_mixture(x, T)

    if eos.upper() == 'IDEAL':
        return h_ideal

    a_i = {}
    b_i = {}
    da_dT_i = {}

    for c in x:
        data = EOS_COMPONENT_DATA[c]
        Tc, Pc, w = data['Tc'], data['Pc'], data['omega']
        Tr = T / Tc

        if eos.upper() == 'SRK':
            m = 0.480 + 1.574 * w - 0.176 * (w**2)
            a0 = 0.42748 * ((R_GAS * Tc)**2) / (Pc * 1e5)
            b0 = 0.08664 * (R_GAS * Tc) / (Pc * 1e5)
        else:
            m = 0.37464 + 1.54226 * w - 0.26992 * (w**2)
            a0 = 0.45724 * ((R_GAS * Tc)**2) / (Pc * 1e5)
            b0 = 0.07780 * (R_GAS * Tc) / (Pc * 1e5)

        alpha = (1.0 + m * (1.0 - math.sqrt(Tr)))**2
        a_i[c] = a0 * alpha
        b_i[c] = b0
        sqrt_alpha = math.sqrt(alpha)
        da_dT_i[c] = -a0 * m * sqrt_alpha / math.sqrt(T * Tc)

    a_mix = 0.0
    da_dT_mix = 0.0
    b_mix = sum(x[c] * b_i[c] for c in x)
    comp_list = list(x.keys())

    for i in range(len(comp_list)):
        c_i = comp_list[i]
        for j in range(len(comp_list)):
            c_j = comp_list[j]
            k_ij = get_k_ij(c_i, c_j)
            a_ij = math.sqrt(a_i[c_i] * a_i[c_j]) * (1.0 - k_ij)
            a_mix += x[c_i] * x[c_j] * a_ij
            if a_i[c_i] > 0 and a_i[c_j] > 0:
                da_ij = 0.5 * (da_dT_i[c_i] * math.sqrt(a_i[c_j] / a_i[c_i]) + da_dT_i[c_j] * math.sqrt(a_i[c_i] / a_i[c_j])) * (1.0 - k_ij)
                da_dT_mix += x[c_i] * x[c_j] * da_ij

    A = (a_mix * P_Pa) / ((R_GAS * T)**2)
    B = (b_mix * P_Pa) / (R_GAS * T)

    Z_gas, Z_liquid = solve_cubic_z(A, B, eos=eos)
    Z = Z_gas if phase.lower() in ('gas', 'vapor') else Z_liquid
    Z = max(B + 1e-4, Z)

    if eos.upper() == 'SRK':
        h_res = R_GAS * T * (Z - 1.0) + (T * da_dT_mix - a_mix) / b_mix * math.log(1.0 + B / Z)
    else:
        sqrt2 = math.sqrt(2.0)
        log_arg = (Z + (1.0 + sqrt2) * B) / max(1e-8, Z + (1.0 - sqrt2) * B)
        h_res = R_GAS * T * (Z - 1.0) + (T * da_dT_mix - a_mix) / (2.0 * sqrt2 * b_mix) * math.log(max(1e-8, log_arg))

    return h_ideal + h_res


def _find_bubble_temperature_wilson(
    composition_mol: dict,
    pressure_kPa_a: float,
    t_min: float = 90.0,
    t_max: float = 150.0
) -> float:
    """Finds bubble-point temperature using Wilson K-values (f(0)=0).
    For methane-rich mixtures near 1 bar, Wilson K-values give inaccurate
    results (K_CH4~1 makes f(0)~0 over a range). Returns best estimate."""
    total_pct = sum(composition_mol.values()) or 100.0
    z = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not z:
        z = {'CH4': 1.0}
    P_bar = pressure_kPa_a / 100.0

    def rr0(Tv):
        K = {c: max(1e-12, (EOS_COMPONENT_DATA[c]['Pc'] / P_bar) * math.exp(5.37 * (1.0 + EOS_COMPONENT_DATA[c]['omega']) * (1.0 - EOS_COMPONENT_DATA[c]['Tc'] / Tv))) for c in z}
        return sum(z[c] * (K[c] - 1.0) for c in z)

    f_min, f_max = rr0(t_min), rr0(t_max)
    if f_min > 0:
        return t_min
    if f_max < 0:
        return t_max
    for _ in range(40):
        Tm = 0.5 * (t_min + t_max)
        fm = rr0(Tm)
        if abs(fm) < 1e-8 or (t_max - t_min) < 1e-6:
            return Tm
        t_min, t_max = (Tm, t_max) if fm > 0 else (t_min, Tm)
    return 0.5 * (t_min + t_max)


def _compute_robust_vle_k_values(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR'
) -> dict:
    """
    Computes EOS fugacity-based K-values for a given composition at (T, P).
    Uses composition both as liquid and (bubble-point) vapor estimate.
    Returns K-values dict.
    """
    if eos.upper() not in ('PR', 'SRK'):
        return {}
    T = max(30.0, temperature_k)
    total = sum(composition_mol.values()) or 100.0
    z = {c: v / total for c, v in composition_mol.items() if c in EOS_COMPONENT_DATA and v > 0}
    if not z:
        z = {'CH4': 1.0}

    P_bar = pressure_kPa_a / 100.0
    K_wilson = {}
    for c in z:
        d = EOS_COMPONENT_DATA[c]
        K_wilson[c] = max(1e-12, (d['Pc'] / P_bar) * math.exp(5.37 * (1.0 + d['omega']) * (1.0 - d['Tc'] / T)))

    denom = sum(K_wilson[c] * z[c] for c in z)
    y_bp = {c: K_wilson[c] * z[c] / max(1e-8, denom) for c in z} if denom > 0 else dict(z)

    phi_L = calculate_fugacity_coefficients(z, T, pressure_kPa_a, eos=eos, phase='liquid')
    phi_V = calculate_fugacity_coefficients(y_bp, T, pressure_kPa_a, eos=eos, phase='vapor')

    K_eos = {}
    for c in z:
        K_eos[c] = phi_L.get(c, 1.0) / max(1e-10, phi_V.get(c, 1.0))
    return K_eos


def _compute_h_mix(
    composition_mol: dict,
    temperature_k: float,
    pressure_kPa_a: float,
    eos: str = 'PR'
) -> tuple:
    """
    Computes mixture enthalpy h_mix (J/mol) and VF at (T, P).
    Uses EOS fugacity-based VF when standard VLE flash returns VF=0
    near the bubble point, ensuring a continuous h_mix(T).
    Returns (h_mix, vf, x, y).
    """
    total = sum(composition_mol.values()) or 100.0
    z_frac = {c: v / total for c, v in composition_mol.items() if c in EOS_COMPONENT_DATA and v > 0}
    if not z_frac:
        z_frac = {'CH4': 1.0}

    vle = calculate_two_phase_vle_flash(composition_mol, temperature_k, pressure_kPa_a, eos=eos)
    vf = vle['v_frac_VF']
    x = vle['x_liquid'] if vle['x_liquid'] else z_frac
    y = vle['y_vapor'] if vle['y_vapor'] else z_frac

    if vf <= 0.0:
        eos_for_refine = 'PR' if eos.upper() in ('HEOS', 'GERG2008', 'IDEAL') else eos
        K_eos = _compute_robust_vle_k_values(z_frac, temperature_k, pressure_kPa_a, eos=eos_for_refine)
        if K_eos:
            def rr(vf_val):
                s = 0.0
                for c in z_frac:
                    dk = K_eos[c] - 1.0
                    s += z_frac[c] * dk / (1.0 + vf_val * dk)
                return s

            f0 = rr(0.0)
            f1 = rr(1.0)
            if f0 > 0 and f1 < 0:
                vf_e = 0.05
                for _ in range(30):
                    fv = rr(vf_e)
                    if abs(fv) < 1e-10:
                        break
                    dfv = -sum(z_frac[c] * ((K_eos[c] - 1.0)**2) / ((1.0 + vf_e * (K_eos[c] - 1.0))**2) for c in z_frac)
                    if abs(dfv) > 1e-12:
                        vf_e -= fv / dfv
                    vf_e = max(1e-8, min(0.999999, vf_e))

                if 0 < vf_e < 1.0:
                    vf = vf_e
                    x = {c: z_frac[c] / (1.0 + vf * (K_eos[c] - 1.0)) for c in z_frac}
                    sx = sum(x.values())
                    x = {c: v / sx for c, v in x.items()} if sx > 0 else z_frac
                    y = {c: K_eos[c] * x[c] for c in z_frac}
                    sy = sum(y.values())
                    y = {c: v / sy for c, v in y.items()} if sy > 0 else z_frac

    if vf <= 0.0:
        h = calculate_h_total_mixture(x, temperature_k, pressure_kPa_a, eos=eos, phase='liquid', _isenthalpic_consistent=True)
    elif vf >= 1.0:
        h = calculate_h_total_mixture(y, temperature_k, pressure_kPa_a, eos=eos, phase='vapor', _isenthalpic_consistent=True)
    else:
        hl = calculate_h_total_mixture(x, temperature_k, pressure_kPa_a, eos=eos, phase='liquid', _isenthalpic_consistent=True)
        hv = calculate_h_total_mixture(y, temperature_k, pressure_kPa_a, eos=eos, phase='vapor', _isenthalpic_consistent=True)
        h = vf * hv + (1.0 - vf) * hl

    return h, vf, x, y


def calculate_isenthalpic_flash(
    composition_mol: dict,
    t_feed_k: float,
    p_feed_kPa_a: float,
    p_flash_kPa_a: float,
    eos: str = 'PR',
    t_min_k: float = 90.0,
    t_max_k: float = 200.0,
    tol: float = 0.1,
    max_iter: int = 40
) -> dict:
    """
    Isenthalpic (PH) flash: expand feed from (T_feed, P_feed) to P_flash.
    Solves h_mix(T_flash, P_flash) = h_feed(T_feed, P_feed) for T_flash and VF.
    Uses _compute_h_mix with EOS-based VF refinement for continuity.

    Supports PR, SRK, HEOS (GERG-2008), and Ideal Gas EOS.
    Returns dict: v_frac_VF, flash_pct, T_flash_K, h_feed_J_mol,
                  y_vapor, x_liquid, eos_used, converged
    """
    total_pct = sum(composition_mol.values()) or 100.0
    z = {c: pct / total_pct for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not z:
        z = {'CH4': 1.0}

    T_feed = max(30.0, t_feed_k)
    P_feed = max(1.0, p_feed_kPa_a)
    P_flash = max(1.0, p_flash_kPa_a)

    h_feed = calculate_h_total_mixture(z, T_feed, P_feed, eos=eos, phase='liquid', _isenthalpic_consistent=True)

    h_low, vf_low, _, _ = _compute_h_mix(z, t_min_k, P_flash, eos=eos)
    h_high, vf_high, _, _ = _compute_h_mix(z, t_max_k, P_flash, eos=eos)

    # Enthalpy is evaluated with the PR reference for reference-state consistency
    # whenever HEOS/IDEAL is requested (documented design choice; reported to the UI).
    enthalpy_model = 'PR' if eos.upper() in ('HEOS', 'GERG2008', 'IDEAL') else eos.upper()

    if h_feed <= h_low:
        return {
            'v_frac_VF': 0.0, 'flash_pct': 0.0,
            'T_flash_K': t_min_k, 'h_feed_J_mol': h_feed,
            'y_vapor': z, 'x_liquid': z,
            'eos_used': eos.upper(), 'enthalpy_model': enthalpy_model,
            'search_bound_hit': True, 'converged': True
        }
    if h_feed >= h_high:
        return {
            'v_frac_VF': 1.0, 'flash_pct': 100.0,
            'T_flash_K': t_max_k, 'h_feed_J_mol': h_feed,
            'y_vapor': z, 'x_liquid': z,
            'eos_used': eos.upper(), 'enthalpy_model': enthalpy_model,
            'search_bound_hit': True, 'converged': True
        }

    T_low, T_high = t_min_k, t_max_k
    f_low = h_low - h_feed

    x_mid, y_mid = z, z
    converged, T_mid, vf_mid = False, 0.5 * (T_low + T_high), 0.0

    # For near-pure compositions (e.g. single component), the two-phase
    # region is a single temperature (T_sat). Detect and solve directly.
    _nc = sum(1 for c in z if z[c] > 0.001)
    if _nc <= 1 or max(z.values()) > 0.995:
        # Find phase boundary: scan for T where VF transitions from 0 to 1
        _T_probe = T_low
        _step = 0.5
        _vf_prev = 0.0
        _T_sat = None
        while _T_probe < T_high:
            _, vf_p, _, _ = _compute_h_mix(z, _T_probe, P_flash, eos=eos)
            if vf_p > 0.001:
                _T_sat = _T_probe
                break
            _T_probe += _step
        if _T_sat is not None:
            h_liq_sat = calculate_h_total_mixture(z, _T_sat, P_flash, eos=eos, phase='liquid', _isenthalpic_consistent=True)
            h_vap_sat = calculate_h_total_mixture(z, _T_sat, P_flash, eos=eos, phase='vapor', _isenthalpic_consistent=True)
            if h_liq_sat < h_feed < h_vap_sat and (h_vap_sat - h_liq_sat) > 1e-6:
                vf_sat = (h_feed - h_liq_sat) / (h_vap_sat - h_liq_sat)
                return {
                    'v_frac_VF': max(0.0, min(1.0, vf_sat)),
                    'flash_pct': max(0.0, min(100.0, vf_sat * 100.0)),
                    'T_flash_K': _T_sat,
                    'h_feed_J_mol': h_feed,
                    'y_vapor': z, 'x_liquid': z,
                    'eos_used': eos.upper(), 'enthalpy_model': enthalpy_model,
                    'search_bound_hit': False, 'converged': True
                }

    for iteration in range(max_iter):
        T_mid = 0.5 * (T_low + T_high)
        h_mid, vf_mid, x_mid, y_mid = _compute_h_mix(z, T_mid, P_flash, eos=eos)
        f_mid = h_mid - h_feed

        if abs(f_mid) < tol or (T_high - T_low) < 1e-4:
            converged = True
            break

        if f_mid * f_low > 0:
            T_low, f_low = T_mid, f_mid
        else:
            T_high = T_mid

    return {
        'v_frac_VF': max(0.0, min(1.0, vf_mid)),
        'flash_pct': max(0.0, min(100.0, vf_mid * 100.0)),
        'T_flash_K': T_mid if converged else 0.5 * (T_low + T_high),
        'h_feed_J_mol': h_feed,
        'y_vapor': y_mid, 'x_liquid': x_mid,
        'eos_used': eos.upper(), 'enthalpy_model': enthalpy_model,
        'search_bound_hit': False, 'converged': converged
    }


def calculate_bubble_point_temperature(
    composition_mol: dict,
    pressure_kPa_a: float,
    eos: str = 'PR',
    t_min_k: float = 85.0,
    t_max_k: float = 165.0,
    step_k: float = 2.0,
    tol: float = 0.05
) -> float:
    """
    Calculates bubble-point temperature T_bubble (K) where liquid begins vaporizing (V/F = 0).
    Condition: sum(z_i * (K_i - 1)) = 0 at V/F = 0 using EOS fugacity-coupled K-values.
    Uses an ascending bracket search from t_min_k to guarantee locating the true bubble-point
    without being affected by high-temperature dense gas / supercritical single-phase root collapse.
    """
    total = sum(composition_mol.values()) or 100.0
    z = {c: pct / total for c, pct in composition_mol.items() if c in EOS_COMPONENT_DATA and pct > 0}
    if not z:
        z = {'CH4': 1.0}

    eos_eff = eos if eos.upper() in ('PR', 'SRK') else 'PR'

    def eval_f0(T_val):
        K_eos = _compute_robust_vle_k_values(z, T_val, pressure_kPa_a, eos=eos_eff)
        if not K_eos:
            P_bar = pressure_kPa_a / 100.0
            K_eos = {c: max(1e-12, (EOS_COMPONENT_DATA[c]['Pc'] / P_bar) * math.exp(5.37 * (1.0 + EOS_COMPONENT_DATA[c]['omega']) * (1.0 - EOS_COMPONENT_DATA[c]['Tc'] / T_val))) for c in z}
        return sum(z[c] * (K_eos[c] - 1.0) for c in z)

    t_curr = t_min_k
    f_curr = eval_f0(t_curr)
    if f_curr >= 0:
        return float(t_min_k)

    t_prev, f_prev = t_curr, f_curr
    low, high = None, None

    while t_curr < t_max_k:
        t_curr = min(t_curr + step_k, t_max_k)
        f_curr = eval_f0(t_curr)
        if f_curr >= 0 and f_prev < 0:
            low, high = t_prev, t_curr
            break
        t_prev, f_prev = t_curr, f_curr

    if low is None:
        return float(t_max_k)

    for _ in range(35):
        mid = 0.5 * (low + high)
        if (high - low) < tol:
            return float(mid)
        f_mid = eval_f0(mid)
        if abs(f_mid) < 1e-5:
            return float(mid)
        if f_mid > 0:
            high = mid
        else:
            low = mid
    return float(0.5 * (low + high))


