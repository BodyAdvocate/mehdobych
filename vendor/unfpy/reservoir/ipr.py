"""IPR (Inflow Performance Relationship) by Vogel method — port of VBA CReservoirVogel."""

from unfpy.core.interpolation import Interpolation
from unfpy.core.numba_utils import njit


@njit
def _vogel_q_liq_jit(p_wf_atma, p_res_atma, q_test, p_test, fw_perc, pb_atma):
    """
    Расчёт дебита жидкости по Вогелю (JIT-ядро).

    :param p_wf_atma: забойное давление, атма. Type: float
    :param p_res_atma: пластовое давление, атма. Type: float
    :param q_test: тестовый дебит, м3/сут. Type: float
    :param p_test: тестовое давление, атма. Type: float
    :param fw_perc: обводнённость, %. Type: float
    :param pb_atma: давление насыщения, атма. Type: float
    :return: дебит жидкости, м3/сут. Type: float
    """
    if p_wf_atma >= p_res_atma:
        return 0.0
    if p_wf_atma < 0:
        p_wf_atma = 0.0

    pb = pb_atma if pb_atma > 0 else p_res_atma
    fw = fw_perc / 100.0

    # Inline _calc_q_max
    if p_res_atma <= 0 or q_test <= 0:
        q_max = 0.0
    elif pb >= p_res_atma:
        vogel_test = 1 - 0.2 * (p_test / pb) - 0.8 * (p_test / pb) ** 2
        if vogel_test <= 0:
            q_max = q_test
        else:
            q_oil_max = q_test * (1 - fw) / vogel_test
            q_wat_max = q_test * fw / (1 - p_test / p_res_atma) if p_test < p_res_atma else 0.0
            q_max = q_oil_max + q_wat_max
    else:
        dp_test = p_res_atma - p_test
        if dp_test <= 0:
            q_max = 0.0
        else:
            J = q_test / dp_test
            q_max = J * p_res_atma

    if q_max <= 0:
        return 0.0

    if p_wf_atma >= pb:
        q = q_max * (1 - p_wf_atma / p_res_atma)
    else:
        if pb >= p_res_atma:
            vogel_test = 1 - 0.2 * (p_test / pb) - 0.8 * (p_test / pb) ** 2
            if vogel_test <= 0:
                vogel_test = 1.0
            q_oil_max = q_test * (1 - fw) / vogel_test
            q_wat_max = q_test * fw / (1 - p_test / p_res_atma) if p_test < p_res_atma else 0.0
            q_oil = q_oil_max * (1 - 0.2 * (p_wf_atma / pb) - 0.8 * (p_wf_atma / pb) ** 2)
            q_wat = q_wat_max * (1 - p_wf_atma / p_res_atma)
            q = q_oil + q_wat
        else:
            q_at_pb = q_max * (1 - pb / p_res_atma)
            J = q_max / p_res_atma
            q_vogel_max = q_at_pb + J * pb / 1.8
            q_oil_part = (q_vogel_max - q_at_pb) * (1 - fw)
            q_oil = q_at_pb * (1 - fw) + q_oil_part * (1 - 0.2 * (p_wf_atma / pb) - 0.8 * (p_wf_atma / pb) ** 2)
            q_wat = (q_at_pb + (q_vogel_max - q_at_pb)) * fw * (1 - p_wf_atma / p_res_atma)
            q = q_oil + q_wat

    return max(0.0, q)


@njit
def _solve_pwf_bisection_jit(q_liq_sm3day, p_res_atma, q_test, p_test, fw_perc, pb_atma):
    """
    Bisection для нахождения p_wf по заданному q_liq.

    :param q_liq_sm3day: дебит жидкости, м3/сут. Type: float
    :param p_res_atma: пластовое давление, атма. Type: float
    :param q_test: тестовый дебит, м3/сут. Type: float
    :param p_test: тестовое давление, атма. Type: float
    :param fw_perc: обводнённость, %. Type: float
    :param pb_atma: давление насыщения, атма. Type: float
    :return: забойное давление, атма. Type: float
    """
    if q_liq_sm3day <= 0.0:
        return p_res_atma
    p_lo, p_hi = 0.0, p_res_atma
    for _ in range(100):
        p_mid = (p_lo + p_hi) / 2.0
        q_mid = _vogel_q_liq_jit(p_mid, p_res_atma, q_test, p_test, fw_perc, pb_atma)
        if abs(q_mid - q_liq_sm3day) < 0.01:
            return p_mid
        if q_mid > q_liq_sm3day:
            p_lo = p_mid
        else:
            p_hi = p_mid
    return (p_lo + p_hi) / 2.0


class IPRVogel:
    """
    IPR by Vogel method for oil wells.

    Implements the Vogel IPR correlation with support for water production.
    """

    def __init__(self) -> None:
        """
        Initialise IPR Vogel with default parameters.

        :return: None
        """
        self.p_res_atma: float = 0.0
        self.q_test_sm3day: float = 100.0
        self.p_test_atma: float = 200.0
        self.fw_perc: float = 0.0
        self.pb_atma: float = -1.0

    @property
    def pb_calc_atma(self) -> float:
        """
        Effective bubble point pressure.

        Uses pb_atma if positive, otherwise uses p_res_atma. Type: float
        """
        return self.pb_atma if self.pb_atma > 0 else self.p_res_atma

    @property
    def pi_sm3day_atm(self) -> float:
        """
        Productivity index from test point.

        :return: PI in sm3/day/atm. Type: float
        """
        if self.p_res_atma <= 0:
            return 0.0
        dp = self.p_res_atma - self.p_test_atma
        if dp <= 0:
            return 0.0
        return self.q_test_sm3day / dp

    def calc_q_liq_sm3day(self, p_wf_atma: float) -> float:
        """
        Calculate liquid rate at given bottomhole pressure.

        :param p_wf_atma: Bottomhole flowing pressure, atma. Type: float
        :return: Liquid rate, sm3/day. Type: float
        """
        return _vogel_q_liq_jit(
            p_wf_atma,
            self.p_res_atma,
            self.q_test_sm3day,
            self.p_test_atma,
            self.fw_perc,
            self.pb_atma,
        )

    def _calc_q_max(self, fw: float, pb: float) -> float:
        """
        Calculate AOF (absolute open flow) from test point.

        :param fw: Water fraction (0-1). Type: float
        :param pb: Bubble point pressure. Type: float
        :return: AOF rate, sm3/day. Type: float
        """
        p_test = self.p_test_atma
        q_test = self.q_test_sm3day
        p_res = self.p_res_atma

        if p_res <= 0 or q_test <= 0:
            return 0.0

        if pb >= p_res:
            vogel_test = 1 - 0.2 * (p_test / pb) - 0.8 * (p_test / pb) ** 2
            if vogel_test <= 0:
                return q_test
            q_oil_max = q_test * (1 - fw) / vogel_test
            q_wat_max = q_test * fw / (1 - p_test / p_res) if p_test < p_res else 0
            return q_oil_max + q_wat_max
        else:
            dp_test = p_res - p_test
            if dp_test <= 0:
                return 0.0
            J = q_test / dp_test
            return J * p_res

    def calc_p_wf_atma(self, q_liq_sm3day: float) -> float:
        """
        Calculate bottomhole pressure for given rate (inverse of calc_q_liq).

        Uses bisection method. Type: float

        :param q_liq_sm3day: Liquid rate, sm3/day. Type: float
        :return: Bottomhole flowing pressure, atma. Type: float
        """
        return _solve_pwf_bisection_jit(
            q_liq_sm3day,
            self.p_res_atma,
            self.q_test_sm3day,
            self.p_test_atma,
            self.fw_perc,
            self.pb_atma,
        )

    def build_ipr_curve(self, n_points: int = 50) -> Interpolation:
        """
        Build IPR curve as Interpolation object (q vs p_wf).

        :param n_points: Number of points. Type: int
        :return: Interpolation(p_wf, q_liq). Type: Interpolation
        """
        crv = Interpolation('p_wf_atma', 'q_liq_sm3day')
        for i in range(n_points + 1):
            p = self.p_res_atma * i / n_points
            q = self.calc_q_liq_sm3day(p)
            crv.add_point(p, q)
        return crv
