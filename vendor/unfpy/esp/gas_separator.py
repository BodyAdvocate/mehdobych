"""ESP gas separator: port of VBA CESPGasSep."""

import numpy as np

from unfpy.core.numba_utils import njit
from unfpy.esp.gas_separator_njit import sepfactor_jit

# Separator type constants (1-indexed to match VBA)
GDNK5 = 1
VGSA = 2
GDNK5A = 3
GSA5_1 = 4
GSA5_3 = 5
GSA5_4 = 6
GSAN_5A = 7
GSD_5A = 8
GSD5 = 9
MNGB5_3 = 10
MNGB5A_3 = 11
MNGDB5_3 = 12
MNGDB5A_3 = 13
MNGSL5A_M = 14
MNGSL5A_TM = 15
MNGSL5_M = 16
MNGSL5_TM = 17
MNGSLM5 = 18
MNGD5 = 19
GSIK5A = 20
DSR338 = 21
GSR400 = 22
GSV400 = 23
GSVHV400 = 24
GSR538 = 25
GSVHV538 = 26
FSR400_OLD = 27
GRS513_OLD = 28
HRS675 = 29

SEP_NAMES = {
    1: 'GDNK5',
    2: 'VGSA (VORTEX)',
    3: 'GDNK5A',
    4: 'GSA5-1',
    5: 'GSA5-3',
    6: 'GSA5-4',
    7: 'GSAN-5A',
    8: 'GSD-5A',
    9: 'GSD5',
    10: '3MNGB5',
    11: '3MNGB5A',
    12: '3MNGDB5',
    13: '3MNGDB5A',
    14: 'MNGSL5A-M',
    15: 'MNGSL5A-TM',
    16: 'MNGSL5-M',
    17: 'MNGSL5-TM',
    18: 'MNGSLM 5',
    19: 'MNGD 5',
    20: 'GSIK 5A',
    21: '338DSR',
    22: '400GSR',
    23: '400GSV',
    24: '400GSVHV',
    25: '538 GSR',
    26: '538 GSVHV',
    27: '400FSR(OLD)',
    28: '513GRS(OLD)',
    29: '675HRS',
}

# Operating limits arrays (index 0 = sep_type 1)
_GMIN = [6, 5, 9, 8, 6, 7, 10, 11, 5, 6, 11, 9, 11, 10, 11, 11, 10, 11, 5, 13, 2, 2, 2, 2, 2, 2, 2, 2, 2]
_GMAX = [
    81,
    75,
    72,
    64,
    66,
    73,
    73,
    73,
    61,
    73,
    69,
    69,
    58,
    62,
    67,
    74,
    73,
    66,
    62,
    74,
    75,
    80,
    80,
    80,
    80,
    90,
    93,
    97,
    99.5,
]
_QMIN = [
    50,
    50,
    80,
    50,
    50,
    50,
    80,
    65,
    50,
    50,
    70,
    50,
    80,
    80,
    80,
    50,
    50,
    50,
    50,
    80,
    10,
    10,
    10,
    10,
    10,
    10,
    10,
    10,
    10,
]
_QMAX = [
    200,
    300,
    350,
    200,
    80,
    200,
    350,
    350,
    200,
    200,
    350,
    200,
    350,
    350,
    350,
    200,
    200,
    200,
    200,
    350,
    250,
    360,
    405,
    650,
    830,
    1300,
    360,
    680,
    2100,
]
_FMIN = [2037.0] * 29
_FMAX = [4074.0] * 29

# Polynomial coefficients THETA[sep_type-1][param-1], 12 params per separator
# Formula: T1*g^4 + T2*g^3 + T3*g^2*q + T4*g^2 + T5*g*q + T6*g*f +
#           T7*q^2 + T8*q*f + T9*g + T10*q + T11*f + T12
_THETA = [
    # sep 1 GDNK5
    [
        0.0000087993,
        -0.0014178073,
        -0.0000397231,
        0.0529674339,
        0.0028493727,
        -0.0001228876,
        -0.0003862197,
        0.0000106863,
        0.5323060089,
        -0.1045923688,
        0.0042861775,
        53.8027001706,
    ],
    # sep 2 VGSA
    [
        -0.0000033628,
        -0.000113117,
        -0.0000184548,
        0.0379809715,
        0.0002438456,
        -0.000187424,
        0.0000051195,
        -0.0000281111,
        0.3766056508,
        0.0181773837,
        0.0142218617,
        -15.4481969434,
    ],
    # sep 3 GDNK5A
    [
        0.0000193145,
        -0.0032176704,
        -0.0000268557,
        0.1586937256,
        0.001828688,
        0.0000708432,
        0.0000909372,
        0.000002863,
        -2.2448483948,
        -0.1327032137,
        -0.0030459177,
        83.023509036,
    ],
    # sep 4 GSA5-1
    [
        -0.0000121897,
        0.0025164879,
        -0.0000028248,
        -0.1863706573,
        -0.0007591736,
        0.0002146303,
        0.0001319112,
        0.0000187202,
        4.7766561554,
        -0.248984867,
        -0.0078065695,
        26.2222417751,
    ],
    # sep 5 GSA5-3
    [
        0.000010823,
        -0.0009684032,
        0.0000130572,
        -0.0108147984,
        -0.0014076182,
        -0.00016922,
        0.0007632356,
        0.0000450615,
        2.4191921328,
        -0.5524742079,
        0.0039670382,
        36.3660078595,
    ],
    # sep 6 GSA5-4
    [
        0.0000058748,
        -0.0010769325,
        -0.0001222593,
        0.0440466354,
        0.0059103956,
        -0.0000181232,
        -0.0001555878,
        -0.0000124109,
        0.7733866636,
        -0.118996349,
        0.0028025138,
        37.2251716889,
    ],
    # sep 7 GSAN-5A
    [
        0.000012022,
        -0.0017563374,
        -0.000064176,
        0.0516750115,
        0.0036795894,
        -0.0001779426,
        0.0001613525,
        0.0000084679,
        1.6141781555,
        -0.2709599353,
        0.0053775602,
        49.926744881,
    ],
    # sep 8 GSD-5A
    [
        0.0000116489,
        -0.0017284962,
        -0.0000885852,
        0.0748456716,
        0.003782259,
        0.0000198235,
        0.00019585,
        0.0000094082,
        -0.1554049804,
        -0.2084908311,
        0.0000103522,
        55.7924480363,
    ],
    # sep 9 GSD5
    [
        -0.0000175932,
        0.0019442256,
        0.000046518,
        -0.0915221068,
        -0.0045489642,
        0.0001682606,
        0.000113029,
        0.0000093349,
        2.3354157928,
        -0.138238023,
        -0.0032357402,
        25.9629556167,
    ],
    # sep 10 3MNGB5
    [
        0.000002168,
        -0.000580099,
        -0.000029187,
        0.0295065279,
        0.0021737201,
        -0.0001052936,
        0.0005934199,
        -0.0000239206,
        0.7706293953,
        -0.2349725504,
        0.0077944851,
        22.0384189232,
    ],
    # sep 11 3MNGB5A
    [
        0.0000116564,
        -0.0020258339,
        -0.0000132657,
        0.0995299309,
        -0.0007598466,
        -0.0000548158,
        -0.0000563956,
        -0.000010392,
        -0.2427459027,
        0.0202310281,
        0.0075101346,
        4.27422002,
    ],
    # sep 12 3MNGDB5
    [
        0.0000056722,
        -0.0009737803,
        0.0000005938,
        0.0385538944,
        -0.0007528789,
        0.0000842402,
        0.000261956,
        -0.0000111876,
        0.6643632145,
        -0.1234937687,
        -0.0035724804,
        40.793213002,
    ],
    # sep 13 3MNGDB5A
    [
        0.0000417791,
        -0.0056881068,
        0.0000136645,
        0.2398766601,
        -0.0015630531,
        -0.0000285158,
        -0.0000045129,
        -0.0000097042,
        -2.1483675056,
        0.0024168463,
        0.002841826,
        15.9686497148,
    ],
    # sep 14 MNGSL5A-M
    [
        0.0000124079,
        -0.0018989305,
        -0.0000685307,
        0.0923074028,
        0.0028970542,
        0.0000901038,
        -0.0000619527,
        0.000007167,
        -1.0808076124,
        -0.0810091369,
        -0.0071249283,
        67.7249657484,
    ],
    # sep 15 MNGSL5A-TM
    [
        0.0000019904,
        -0.0005274256,
        -0.0000001321,
        0.0134467294,
        -0.0001740387,
        0.0001078648,
        0.000037294,
        -0.0000022572,
        1.1347218547,
        -0.0796020472,
        -0.0092552662,
        58.1899663666,
    ],
    # sep 16 MNGSL5-M
    [
        -0.0000025266,
        0.00047723,
        -0.0000944762,
        -0.0398647861,
        0.0041625028,
        -0.000070289,
        0.0009218642,
        0.0000009868,
        2.3891544407,
        -0.4062646547,
        -0.001223861,
        46.3205673503,
    ],
    # sep 17 MNGSL5-TM
    [
        0.0000070011,
        -0.0011447747,
        -0.0000773086,
        0.0451625345,
        0.0050233714,
        0.0001828168,
        0.0001230263,
        0.000026509,
        0.2681015918,
        -0.2887132557,
        -0.0155483915,
        82.5608915421,
    ],
    # sep 18 MNGSLM 5
    [
        0.0000131145,
        -0.0020218787,
        -0.0000752502,
        0.0889028466,
        0.002430388,
        0.0000726508,
        0.0006097805,
        0.0000283123,
        -0.9279795475,
        -0.4347461705,
        -0.0039938935,
        93.9145436659,
    ],
    # sep 19 MNGD 5
    [
        0.0000085993,
        -0.0012006374,
        0.0000199194,
        0.0153486403,
        -0.0011703937,
        0.0001431831,
        -0.0001461161,
        0.000014851,
        1.6030972398,
        -0.1368893957,
        -0.0037610015,
        37.8893186113,
    ],
    # sep 20 GSIK 5A
    [
        0.0000052149,
        -0.0008542311,
        0.0000188589,
        0.0270391744,
        -0.0018547051,
        -0.0000847238,
        -0.0001708993,
        0.0000330029,
        1.0747595188,
        -0.2605626409,
        -0.004685222,
        78.1426121405,
    ],
    # sep 21 338DSR
    [
        -0.0000057686,
        0.0017841804,
        0.0001483174,
        -0.2064464015,
        -0.0219079147,
        -0.0000000207,
        -0.0000164214,
        -0.0000000065,
        8.8977452453,
        0.2993764227,
        0.0000023453,
        26.5902172049,
    ],
    # sep 22 400GSR
    [
        -0.0000148823,
        0.0031307273,
        0.0001281999,
        -0.2532762045,
        -0.0165203227,
        0.0000000001,
        0.0000364149,
        0.0000000001,
        8.6246826085,
        0.2111779388,
        -0.000000021,
        29.5491379611,
    ],
    # sep 23 400GSV
    [
        -0.0000104298,
        0.002208906,
        0.00011223,
        -0.1895447082,
        -0.0146300899,
        -0.0000000012,
        0.0001615412,
        -0.0000000002,
        7.0218835769,
        0.1291558283,
        0.0000001235,
        43.5724349818,
    ],
    # sep 24 400GSVHV
    [
        -0.0000112867,
        0.0028143661,
        0.0000373215,
        -0.2574502614,
        -0.0058632671,
        0.0000000005,
        -0.0000035432,
        0.0000000002,
        9.0898405078,
        0.0944206556,
        -0.0000001149,
        28.8052225675,
    ],
    # sep 25 538 GSR
    [
        -0.0000047317,
        0.0014358247,
        0.0000360452,
        -0.1647687447,
        -0.0052902961,
        0.0000000002,
        -0.000023142,
        0.0,
        6.9898540248,
        0.0937383503,
        -0.0000000372,
        38.5321169147,
    ],
    # sep 26 538 GSVHV
    [
        -0.0000066665,
        0.0016477688,
        0.0000234341,
        -0.1609884272,
        -0.0034313902,
        -0.0000000017,
        0.0000039671,
        -0.0000000001,
        6.2720389162,
        0.043843296,
        0.0000001602,
        48.4084469733,
    ],
    # sep 27 400FSR(OLD)
    [
        -0.0000133811,
        0.003036567,
        0.000086037,
        -0.2611712442,
        -0.0125172084,
        -0.0000000021,
        0.0000545221,
        -0.0000000003,
        9.0760388084,
        0.1543012733,
        0.0000002117,
        32.0977307469,
    ],
    # sep 28 513GRS(OLD)
    [
        -0.0000125759,
        0.0028445982,
        0.0000370209,
        -0.2395693671,
        -0.0056313278,
        0.0000000003,
        0.0000484194,
        0.0,
        8.0537813544,
        0.0446873619,
        -0.0000000348,
        45.0662007633,
    ],
    # sep 29 675HRS
    [
        -0.0000019919,
        0.0006438949,
        0.0000134658,
        -0.0903471166,
        -0.0020142629,
        -0.0000000004,
        0.0000019207,
        0.0,
        4.5220839775,
        0.0248272635,
        0.0000000365,
        58.3191138042,
    ],
]


_SEP_TYPES = len(_GMIN)

_THETA_ARR = np.array(_THETA, dtype=np.float64).flatten()
_GMIN_ARR = np.array(_GMIN, dtype=np.float64)
_GMAX_ARR = np.array(_GMAX, dtype=np.float64)
_QMIN_ARR = np.array(_QMIN, dtype=np.float64)
_QMAX_ARR = np.array(_QMAX, dtype=np.float64)


def my_gmin(sep_type: int) -> float:
    """
    Minimum gas fraction for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Min gas fraction, %. Type: float
    """
    return _GMIN[sep_type - 1]


def my_gmax(sep_type: int) -> float:
    """
    Maximum gas fraction for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Max gas fraction, %. Type: float
    """
    return _GMAX[sep_type - 1]


def my_qmin(sep_type: int) -> float:
    """
    Minimum flow rate for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Min flow rate, m3/day. Type: float
    """
    return _QMIN[sep_type - 1]


def my_qmax(sep_type: int) -> float:
    """
    Maximum flow rate for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Max flow rate, m3/day. Type: float
    """
    return _QMAX[sep_type - 1]


def my_fmin(sep_type: int) -> float:
    """
    Minimum rotor speed for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Min speed, rpm. Type: float
    """
    return _FMIN[sep_type - 1]


def my_fmax(sep_type: int) -> float:
    """
    Maximum rotor speed for operating range.

    :param sep_type: Separator type 1-29. Type: int
    :return: Max speed, rpm. Type: float
    """
    return _FMAX[sep_type - 1]


def my_inarea(sep_type: int, g: float, q: float, f: float, param: str = 'GQF') -> bool:
    """
    Check if operating point is within valid range for the separator.

    :param sep_type: Separator type 1-29. Type: int
    :param g: Gas fraction, %. Type: float
    :param q: Flow rate, m3/day. Type: float
    :param f: Rotor speed, rpm. Type: float
    :param param: Axes to check: "GQF","GQ","GF","QF","G","Q","F". Type: str
    :return: True if within range. Type: bool
    """
    if param in ('GQF', 'G', 'GQ', 'GF') and (g < my_gmin(sep_type) or g > my_gmax(sep_type)):
        return False
    if param in ('GQF', 'Q', 'GQ', 'QF') and (q < my_qmin(sep_type) or q > my_qmax(sep_type)):
        return False
    return not (param in ('GQF', 'F', 'GF', 'QF') and (f < my_fmin(sep_type) or f > my_fmax(sep_type)))


def my_sepfactor_approx(sep_type: int, g: float, q: float, f: float, deriv: str = '0') -> float:
    """
    Polynomial surface approximation of separation factor.

    :param sep_type: Separator type 1-29. Type: int
    :param g: Gas fraction, %. Type: float
    :param q: Flow rate, m3/day. Type: float
    :param f: Rotor speed, rpm. Type: float
    :param deriv: Derivative mode: "0","dG","dQ","dF". Type: str
    :return: Separation factor or its partial derivative, %. Type: float
    """
    t = _THETA[sep_type - 1]
    if deriv == '0':
        return (
            t[0] * g**4
            + t[1] * g**3
            + t[2] * g**2 * q
            + t[3] * g**2
            + t[4] * g * q
            + t[5] * g * f
            + t[6] * q**2
            + t[7] * q * f
            + t[8] * g
            + t[9] * q
            + t[10] * f
            + t[11]
        )
    if deriv == 'dG':
        return 4 * t[0] * g**3 + 3 * t[1] * g**2 + 2 * t[2] * g * q + 2 * t[3] * g + t[4] * q + t[5] * f + t[8]
    if deriv == 'dQ':
        return t[2] * g**2 + t[4] * g + 2 * t[6] * q + t[7] * f + t[9]
    # dF
    return t[5] * g + t[7] * q + t[10]


def my_sepfactor(sep_type: int, g: float, q: float, f: float) -> float:
    """
    Коэффициент сепарации с экстраполяцией за пределами рабочей области.

    :param sep_type: Тип сепаратора 1-29. Type: int
    :param g: Объёмная доля газа, %. Type: float
    :param q: Расход, м3/сут. Type: float
    :param f: Частота вращения, об/мин. Type: float
    :return: Коэффициент сепарации, %. Type: float
    """
    return sepfactor_jit(_THETA_ARR, _GMIN_ARR, _GMAX_ARR, _QMIN_ARR, _QMAX_ARR, sep_type - 1, g, q, f)


@njit
def ksep_natural_d(
    gas_frac_d: float,
    rho_liq_kgm3: float,
    rho_gas_kgm3: float,
    sigma_Nm: float,
    mu_liq_cP: float,
    d_cas_m: float,
    d_tub_m: float,
) -> float:
    """
    Natural (gravitational) separation coefficient in annulus.

    Simplified correlation: separation fraction based on terminal velocity
    vs mixture velocity. Returns fraction of gas separated naturally.

    :param gas_frac_d: In-situ gas volume fraction, dimensionless. Type: float
    :param rho_liq_kgm3: Liquid density, kg/m3. Type: float
    :param rho_gas_kgm3: Gas density, kg/m3. Type: float
    :param sigma_Nm: Surface tension, N/m. Type: float
    :param mu_liq_cP: Liquid viscosity, cP. Type: float
    :param d_cas_m: Casing inner diameter, m. Type: float
    :param d_tub_m: Tubing outer diameter, m. Type: float
    :return: Natural separation fraction [0, 1]. Type: float
    """
    if gas_frac_d <= 0 or d_cas_m <= d_tub_m:
        return 0.0
    drho = rho_liq_kgm3 - rho_gas_kgm3
    if drho <= 0 or sigma_Nm <= 0:
        return 0.0
    # Terminal rise velocity (Stokes-like for bubbles)
    v_inf = 1.53 * (9.81 * sigma_Nm * drho / rho_liq_kgm3**2) ** 0.25
    area = 3.14159 * (d_cas_m**2 - d_tub_m**2) / 4.0
    if area <= 0:
        return 0.0
    # Natural separation is limited by terminal velocity
    result = min(1.0, v_inf / max(1e-6, v_inf + gas_frac_d))
    return max(0.0, result)


@njit
def ksep_total_d(ksep_nat: float, ksep_gassep: float) -> float:
    """
    Total separation coefficient combining natural and mechanical separation.

    :param ksep_nat: Natural separation fraction [0, 1]. Type: float
    :param ksep_gassep: Gas separator separation fraction [0, 1]. Type: float
    :return: Total separation fraction [0, 1]. Type: float
    """
    return ksep_nat + (1.0 - ksep_nat) * ksep_gassep


class GasSeparator:
    """
    ESP gas separator model. Port of VBA CESPGasSep.

    Calculates separation factor for a given separator type based on
    polynomial surface approximation with extrapolation outside range.
    """

    def __init__(self, sep_type: int = GDNK5, freq_hz: float = 50.0) -> None:
        """
        Initialize gas separator.

        :param sep_type: Separator type constant (1-29). Type: int
        :param freq_hz: Operating frequency, Hz. Type: float
        """
        self.sep_type = sep_type
        self.freq_hz = freq_hz
        self._sep_factor = 0.0

    @property
    def name(self) -> str:
        """
        Separator name string.

        :return: Separator name. Type: str
        """
        return SEP_NAMES.get(self.sep_type, 'N/A')

    @property
    def sep_factor(self) -> float:
        """
        Last calculated separation factor, %.

        :return: Separation factor [0, 100]. Type: float
        """
        return self._sep_factor

    def calc_separation_factor(self, gas_fraction: float, q_m3day: float, freq_hz: float = -1.0) -> float:
        """
        Calculate separation factor for given operating conditions.

        :param gas_fraction: Gas volume fraction, % (0-100). Type: float
        :param q_m3day: Liquid flow rate, m3/day. Type: float
        :param freq_hz: Rotor speed Hz (-1 = use self.freq_hz). Type: float
        :return: Separation factor, % [0, 100]. Type: float
        """
        f_rpm = (freq_hz if freq_hz > 0 else self.freq_hz) * 60.0
        self._sep_factor = my_sepfactor(self.sep_type, gas_fraction, q_m3day, f_rpm)
        return self._sep_factor
