"""Расчетное ядро стенда: тонкий слой над unfpy.

Что берем из unfpy (без изменений):
  - PVT и свойства потока (Feed)
  - градиент давления многофазного потока и интегрирование по трубе (Pipe)
  - характеристики ЭЦН, база насосов, расчет насоса по ступеням (ESPPump, EquipmentRepository)
  - естественная сепарация (NaturalSeparation) и газосепаратор (GasSeparator)

Что сделано здесь:
  - IPR: композитная кривая Вогеля с поправкой на обводненность (Brown, 1984),
    прямой перенос из unifloc_vba (CReservoirVogel), параметризация через Кпрод
  - сборка скважины (пласт -> ЭК ниже насоса -> прием -> ЭЦН -> НКТ -> устье)
  - узловой анализ: поиск рабочих точек, оценка устойчивости
  - профиль давления по стволу, чувствительность, семейства кривых

Все давления в атм (абс.), дебиты в м3/сут (ст. усл.), глубины в м, диаметры в мм, температуры в °C.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields, replace
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq

import stand._unfpy  # noqa: F401  (сначала путь к вложенной копии unfpy)
import unfpy.esp.gas_separator as gassep_mod
from unfpy.flow.gradient import calc_gradient

from stand import choke as choke_mod
from stand import heat
import unfpy.esp.pump as _unfpy_pump
from scipy.interpolate import CubicHermiteSpline
from unfpy.esp.pump_njit import gas_correction_factor

from stand import marquez
from stand._unfpy import (
    ESP_DB_PATH,
    EquipmentRepository,
    ESPPump,
    Feed,
    GasSeparator,
    NaturalSeparation,
    Pipe,
    feed_mod_after_separation,
)

G = 9.80665
ATM = 101325.0
P_MIN = 1.0  # ниже этого давления считаем, что поток до точки не доходит

PVT_SETS = {0: 'Стендинг', 1: 'Маккейн'}  # наборы PVT-корреляций unfpy (те же, что PVT_corr_set в Unifloc VBA)

# Модели деградации напора по газу: номера и названия как у gas_correct_model в CESPpump (Unifloc VBA)
GAS_MODELS = {
    1: 'Стандартный ЭЦН',
    2: 'С газостабилизирующим модулем',
    3: 'С осевым модулем',
    4: 'С модифицированными ступенями',
    5: 'Стандартный ЭЦН, стенд Горидько (2021)',
    0: 'Без поправки на газ',
}
# Предел по газу на приеме для каждой модели: из комментариев к gas_correct_model в CESPpump
GAS_LIMITS = {0: 0.25, 1: 0.25, 2: 0.50, 3: 0.75, 4: 0.40, 5: 0.25}

# Модели естественной сепарации на приеме: 0 и 1 как у параметра model функции well_ksep_natural_d в Unifloc VBA
NAT_MODELS = {0: 'Упрощенная Маркеса', 1: 'Механистическая Маркеса'}
# затруб (по умолчанию 1): 0 = как было в стенде до версии 0.9; 1 = схема CWellESP из Unifloc VBA; 2 = она же, но скорость газа считается по площади кольца
ANN_MODELS = {0: 'Простая оценка (мертвая нефть)', 1: 'Как в Unifloc VBA (барботаж)', 2: 'Барботаж, площадь кольца'}
H_INTAKE = 0.1  # высота приемной сетки, м (значение по умолчанию в Unifloc)
CALIBR_LI = 2.0  # множитель характерного размера пузырька в механистической модели (как в CWellSeparation)

# температура потока по стволу
# Модели температуры: как TEMP_CALC_METHOD в Unifloc VBA (u7_const) и TempCalcMethod в unfpy.
# Номера стенда сохранены (1 = расчетная, как было), в списке модели идут от простой к сложной.
#   0 = StartEndTemp: от пластовой на забое до заданной на устье по прямой
#   2 = GeoGradTemp: поток имеет температуру породы на каждой глубине (геотерма от поверхности до пласта)
#   1 = AmbientTemp: теплообмен с породой по Хасану-Кабиру (CAmbientFormation)
# LengthTemp (по длине ствола) для вертикальной скважины совпадает с StartEndTemp, отдельно не выведена.
T_MODELS = {0: 'Линейная (задана на устье)', 2: 'По геотерме (поток = порода)', 1: 'Расчетная (теплообмен с породой)'}
# Теплофизика для расчетной модели: значения по умолчанию из CAmbientFormation.Class_Initialize (Unifloc VBA 7.61).
# Те же параметры VBA принимает в encode_t_model (кроме плотности породы: ее VBA снаружи не меняет, в unfpy она есть).
HEAT_PROPS = {  # ключ стенда: (атрибут AmbientFormation в unfpy, значение по умолчанию, мин, макс)
    'k_form': ('therm_cond_form_WmC', 2.4252, 0.3, 8.0),
    'c_form': ('sp_heat_form_JkgC', 200.0, 50.0, 2500.0),
    'rho_form': ('density_form_kgm3', 4000.0, 1500.0, 5000.0),
    'k_cem': ('therm_cond_cement_WmC', 6.965, 0.2, 10.0),
    'k_tub': ('therm_cond_tubing_WmC', 32.0, 5.0, 60.0),
    'k_cas': ('therm_cond_casing_WmC', 32.0, 5.0, 60.0),
    'h_liq': ('ht_casing_liquid_Wm2C', 200.0, 5.0, 1000.0),
    'h_gas': ('ht_casing_gas_Wm2C', 10.0, 0.5, 100.0),
    'h_conv': ('ht_fluid_Wm2C', 200.0, 10.0, 2000.0),
}

CORRELATIONS = {
    0: 'Беггс-Брилл',
    1: 'Ансари',
    4: 'Хагедорн-Браун',
}


# --------------------------------------------------------------------------------------
# Исходные данные
# --------------------------------------------------------------------------------------
@dataclass
class Case:
    """Набор исходных данных одной скважины."""

    # пласт
    p_res: float = 250.0  # пластовое давление, атм
    pi: float = 1.0  # коэффициент продуктивности, м3/сут/атм
    t_res: float = 80.0  # пластовая температура, °C
    # флюид
    fw: float = 30.0  # обводненность, %
    rsb: float = 100.0  # газосодержание нефти при давлении насыщения, м3/м3
    rp: float = 0.0  # замерной газовый фактор, м3/м3 (0 = равен газосодержанию)
    rho_oil: float = 860.0  # плотность нефти в стандартных условиях, кг/м3
    gamma_gas: float = 0.70  # отн. плотность газа (воздух = 1)
    rho_wat: float = 1020.0  # плотность воды в стандартных условиях, кг/м3
    pvt_corr: int = 0  # набор PVT-корреляций: 0 = Стендинг, 1 = Маккейн
    # калибровка флюида по лабораторным данным (0 = взять из корреляции), как в Unifloc
    pb: float = 0.0  # давление насыщения при пластовой температуре, атм
    bob: float = 0.0  # объемный коэффициент нефти при давлении насыщения, м3/м3
    muob: float = 0.0  # вязкость нефти при давлении насыщения, сП
    t_cal: float = 0.0  # температура, при которой определены pb, bob, muob, °C (0 = пластовая, как в Unifloc)
    # скважина
    h_perf: float = 2000.0  # глубина верхних дыр перфорации (вертикаль), м
    d_tub: float = 62.0  # внутренний диаметр НКТ, мм
    d_cas: float = 130.0  # внутренний диаметр эксплуатационной колонны, мм
    p_wh: float = 20.0  # устьевое (буферное) давление, атм
    t_wh: float = 20.0  # температура на устье, °C
    corr: int = 1  # корреляция многофазного потока: по умолчанию Ансари (механистическая, для вертикальной трубы)
    # способ эксплуатации
    lift: str = 'natural'  # 'natural' = фонтан, 'esp' = ЭЦН
    # ЭЦН
    pump_id: str = '1006'  # id насоса в базе unfpy
    stages: int = 300  # число ступеней
    freq: float = 50.0  # частота, Гц
    h_pump: float = 1700.0  # глубина спуска насоса, м
    gas_sep: int = 0  # 0 = нет газосепаратора, иначе тип из базы unfpy (1 = ГДНК5)
    nat_model: int = 0  # естественная сепарация: 0 = упрощенная модель Маркеса, 1 = механистическая (траектория пузырька)
    ann_model: int = 1  # модель затруба, см. ANN_MODELS (на расчет дебита не влияет: только уровень)
    p_cas: float = 10.0  # затрубное давление, атм (для оценки динамического уровня)
    # модель насоса (те же настройки, что у CESPpump в Unifloc)
    gas_model: int = 1  # деградация напора по газу: 0 нет, 1 стандартный ЭЦН, 2-4 газовые модификации, 5 стенд Горидько
    gas_sbs: int = 1  # 1 = поправка на газ пересчитывается на каждом шаге расчета (пачка ступеней, см. _stage_step), 0 = берется по газу на приеме
    visc_corr: int = 1  # 1 = поправка характеристики на вязкость включена
    # стенд насоса (вкладка «Анализ ЭЦН»): условия на приеме. 0 = взять из рабочей точки скважины
    b_pint: float = 0.0  # давление на приеме, атм
    b_tint: float = 0.0  # температура на приеме, °C (0 = по геотерме на глубине спуска)
    b_q: float = 0.0  # дебит жидкости для разбора по ступеням, м3/сут
    b_sep: float = -1.0  # доля газа, уходящая в затруб, % (меньше 0 = считать: естественная сепарация + газосепаратор)
    k_nat_man: float = -1.0  # коэффициент естественной сепарации, % (меньше 0 = считать по модели); как value_manual в Unifloc VBA
    k_gs_man: float = -1.0  # коэффициент сепарации газосепаратора, % (меньше 0 = считать по характеристике)
    choke_d: float = 0.0  # диаметр штуцера, мм (0 = штуцера нет, устьевое давление задано числом p_wh)
    p_line: float = 10.0  # линейное давление после штуцера, атм
    motor_p: float = 0.0  # номинальная мощность ПЭД, кВт (0 = подобрать по рабочей точке)
    motor_u: float = 0.0  # номинальное линейное напряжение ПЭД, В (0 = типовое для этой мощности)
    u_surf: float = 0.0  # напряжение на устье (выход трансформатора), В (0 = чтобы на двигателе было расчетное)
    cable_s: int = 16  # сечение жилы кабеля, мм2
    # температура потока (вкладка «Температура»)
    t_model: int = 1  # 1 = теплообмен с породой (по умолчанию с v0.22.4), 0 = линейно между пластовой и устьевой, 2 = по геотерме
    t_amb: float = 10.0  # температура породы у поверхности, °C (нужна расчетной модели)
    t_days: float = 10.0  # сколько суток скважина работает после запуска (нужно расчетной модели)
    # теплофизика породы и скважины (только расчетной модели), по умолчанию как в Unifloc VBA
    k_form: float = 2.4252  # теплопроводность породы, Вт/м/°C
    c_form: float = 200.0  # удельная теплоемкость породы, Дж/кг/°C
    rho_form: float = 4000.0  # плотность породы, кг/м3
    k_cem: float = 6.965  # теплопроводность цемента, Вт/м/°C
    k_tub: float = 32.0  # теплопроводность стали НКТ, Вт/м/°C
    k_cas: float = 32.0  # теплопроводность стали колонны, Вт/м/°C
    h_liq: float = 200.0  # теплоотдача через затруб с жидкостью, Вт/м2/°C
    h_gas: float = 10.0  # теплоотдача через затруб с газом, Вт/м2/°C
    h_conv: float = 200.0  # теплоотдача от потока к стенке трубы, Вт/м2/°C

    @property
    def gamma_oil(self) -> float:
        """Относительная плотность нефти (вода = 1): в таком виде ее ждет unfpy."""
        return self.rho_oil / 1000.0

    @property
    def gamma_wat(self) -> float:
        """Относительная плотность воды (вода = 1)."""
        return self.rho_wat / 1000.0

    @property
    def rp_eff(self) -> float:
        """Газовый фактор для расчета: заданный или равный газосодержанию."""
        return self.rp if self.rp > 0 else self.rsb

    @property
    def rsb_eff(self) -> float:
        """Газосодержание для расчета. Как в Unifloc, приоритет у газового фактора: если он меньше
        газосодержания, газосодержание принимается равным ему (ГФ замеряют, газосодержание берут из лаборатории)."""
        return min(self.rsb, self.rp_eff)

    @classmethod
    def from_dict(cls, d: dict | None) -> 'Case':
        d = dict(d or {})
        if 'rho_oil' not in d and d.get('gamma_oil') is not None:
            d['rho_oil'] = float(d['gamma_oil']) * 1000.0  # старый формат: относительная плотность
        if 'rho_wat' not in d and d.get('gamma_wat') is not None:
            d['rho_wat'] = float(d['gamma_wat']) * 1000.0
        if 'rsb' not in d and d.get('rp') is not None:
            d['rsb'], d['rp'] = d['rp'], 0.0  # до v0.4 газовый фактор задавал и газосодержание
        kw = {}
        for f in fields(cls):
            if f.name in d and d[f.name] is not None:
                v = d[f.name]
                if f.type in ('float', float):
                    v = float(v)
                elif f.type in ('int', int):
                    v = int(round(float(v)))
                else:
                    v = str(v)
                kw[f.name] = v
        c = cls(**kw)
        c.sanitize()
        return c

    def sanitize(self) -> None:
        """Удерживаем входные данные в физически осмысленных границах."""
        cl = lambda v, lo, hi: max(lo, min(hi, v))  # noqa: E731
        self.p_res = cl(self.p_res, 20.0, 600.0)
        self.pi = cl(self.pi, 0.01, 50.0)
        self.t_res = cl(self.t_res, 20.0, 150.0)
        self.fw = cl(self.fw, 0.0, 99.5)
        auto = lambda v, lo, hi: 0.0 if v <= 0 else cl(v, lo, hi)  # noqa: E731  (0 = «по корреляции»)
        self.rsb = cl(self.rsb, 1.0, 600.0)
        self.rp = auto(self.rp, 1.0, 3000.0)
        self.bob = auto(self.bob, 1.001, 3.0)
        self.muob = auto(self.muob, 0.05, 2000.0)
        if self.pvt_corr not in PVT_SETS:
            self.pvt_corr = 0
        self.rho_oil = cl(self.rho_oil, 700.0, 1000.0)
        self.gamma_gas = cl(self.gamma_gas, 0.55, 1.4)
        self.rho_wat = cl(self.rho_wat, 1000.0, 1250.0)
        self.pb = auto(self.pb, 5.0, 600.0)
        self.t_cal = auto(self.t_cal, 20.0, 150.0)
        self.h_perf = cl(self.h_perf, 300.0, 5000.0)
        self.d_tub = cl(self.d_tub, 30.0, 150.0)
        self.d_cas = cl(self.d_cas, 90.0, 320.0)
        self.p_wh = cl(self.p_wh, 1.0, 150.0)
        self.t_wh = cl(self.t_wh, 0.0, 80.0)
        if self.corr not in CORRELATIONS:
            self.corr = 0
        if self.lift not in ('natural', 'esp'):
            self.lift = 'natural'
        self.stages = int(cl(self.stages, 1, 1000))
        self.freq = cl(self.freq, 25.0, 75.0)
        self.h_pump = cl(self.h_pump, 100.0, self.h_perf - 10.0)
        self.gas_sep = int(self.gas_sep) if int(self.gas_sep) in GAS_SEP_NAMES else 0
        if self.nat_model not in NAT_MODELS:
            self.nat_model = 0
        if self.ann_model not in ANN_MODELS:
            self.ann_model = 1
        self.p_cas = cl(self.p_cas, 1.0, 100.0)
        if self.gas_model not in GAS_MODELS:
            self.gas_model = 1
        self.gas_sbs = 1 if self.gas_sbs else 0
        self.visc_corr = 1 if self.visc_corr else 0
        self.b_pint = auto(self.b_pint, 2.0, 400.0)
        self.b_tint = auto(self.b_tint, 5.0, 150.0)
        self.b_q = auto(self.b_q, 0.5, 5000.0)
        self.b_sep = -1.0 if self.b_sep < 0 else cl(self.b_sep, 0.0, 100.0)
        self.k_nat_man = -1.0 if self.k_nat_man < 0 else cl(self.k_nat_man, 0.0, 100.0)
        self.k_gs_man = -1.0 if self.k_gs_man < 0 else cl(self.k_gs_man, 0.0, 100.0)
        self.choke_d = auto(self.choke_d, 1.5, 40.0)
        self.p_line = cl(self.p_line, 1.0, 150.0)
        self.motor_p = auto(self.motor_p, 5.0, 500.0)
        self.motor_u = auto(self.motor_u, 300.0, 4000.0)
        self.u_surf = auto(self.u_surf, 200.0, 6000.0)
        if self.cable_s not in (10, 16, 25, 35):
            self.cable_s = 16
        if self.t_model not in T_MODELS:
            self.t_model = 1
        self.t_amb = cl(self.t_amb, -5.0, 40.0)
        self.t_days = cl(self.t_days, 0.02, 3650.0)
        for k, (_, _, lo, hi) in HEAT_PROPS.items():
            setattr(self, k, cl(getattr(self, k), lo, hi))

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def t_top(self) -> float:
        """Верхняя точка геотермы: заданная температура на устье или, в расчетной и геотермической моделях, температура породы у поверхности."""
        return self.t_amb if self.t_model in (1, 2) else self.t_wh

    @property
    def t_wh_set(self) -> float:
        """Температура на устье без расчета теплообмена: задана (линейная модель) или равна породе у поверхности (по геотерме)."""
        return self.t_amb if self.t_model == 2 else self.t_wh

    @property
    def heat_props(self) -> dict:
        """Теплофизика для AmbientFormation (имена атрибутов unfpy)."""
        return {attr: float(getattr(self, k)) for k, (attr, *_r) in HEAT_PROPS.items()}

    def t_at(self, h: float) -> float:
        """Геотерма: линейно от устья до пласта."""
        return self.t_top + (self.t_res - self.t_top) * h / self.h_perf


# --------------------------------------------------------------------------------------
# Флюид
# --------------------------------------------------------------------------------------
T_MCCAIN_MIN = 16.0  # °C: ниже набор корреляций Маккейна в unfpy не считается (см. _StandFeed)


class _StandFeed(Feed):
    """Поток unfpy с одной защитой: набор Маккейна не считается при температуре ниже 15,7 °C.

    В плотности нефти по Маккейну (rho_oil_McCain_kgm3) поправка на температуру возводит (T°F - 60) в дробную степень.
    Ниже 60 °F основание отрицательное, плотность и объемный коэффициент получаются NaN, а интегрирование по трубе
    на таком градиенте не заканчивается. В VBA строка та же. Поэтому для набора Маккейна свойства ниже 16 °C
    берутся как при 16 °C.
    """

    def calc(self, p_atma: float, t_C: float, **kw) -> None:
        if self._pvt_correlation == 1 and t_C < T_MCCAIN_MIN:
            t_C = T_MCCAIN_MIN
        super().calc(p_atma, t_C, **kw)


def t_pvt(c: Case, t: float) -> float:
    """Температура, при которой фактически считаются свойства флюида."""
    return max(t, T_MCCAIN_MIN) if c.pvt_corr == 1 else t


@lru_cache(maxsize=512)
def _cal_to_res(gamma_gas: float, gamma_oil: float, gamma_wat: float, rsb: float, rp: float, corr: int,
                pb: float, bob: float, muob: float, t_cal: float, t_res: float) -> tuple:
    """Калибровочные pb, bob, muob, заданные при температуре t_cal, пересчитанные к пластовой температуре.

    В unfpy и Unifloc VBA калибровка привязана к одной температуре (t_res_C, «пластовая температура, при которой заданы
    значения»). Стенд ее не подменяет: unfpy получает пластовую температуру и значения при ней. Пересчет делает сам unfpy:
    флюид с калибровкой при t_cal считается при пластовой температуре, и свойства при давлении насыщения читаются оттуда.
    Так задается та же самая модель флюида (свойства при любых P и T совпадают с прямой передачей t_cal до 1e-8),
    а расчет сепарации на приеме остается таким же, как в unfpy и VBA. Величины, которые не заданы, остаются нулями."""
    f = _StandFeed(gamma_gas=gamma_gas, gamma_oil=gamma_oil, gamma_wat=gamma_wat, rsb_m3m3=rsb, rp_m3m3=rp, q_liq_sm3day=1.0, fw_fr=0.0,
                   pb_atma=pb if pb > 0 else -1.0, b_oilb_m3m3=bob if bob > 0 else -1.0, mu_oilb_cP=muob if muob > 0 else -1.0,
                   t_res_C=t_cal, pvt_correlation=corr)
    f.calc(1.0, t_res)
    pb_res = float(f.pb_calc_atma)
    f.calc(pb_res * PB_UP, t_res)
    return (pb_res if pb > 0 else 0.0, float(f.b_oil_m3m3) if bob > 0 else 0.0, float(f.mu_oil_cP) if muob > 0 else 0.0)


def cal_user(c: Case) -> bool:
    """Калибровка задана при температуре, отличной от пластовой."""
    return c.t_cal > 0 and abs(c.t_cal - c.t_res) > 0.05 and (c.pb > 0 or c.bob > 0 or c.muob > 0)


def cal_res(c: Case) -> tuple:
    """Калибровочные pb, bob, muob при пластовой температуре (0 = по корреляции)."""
    if not cal_user(c):
        return c.pb, c.bob, c.muob
    return _cal_to_res(c.gamma_gas, c.gamma_oil, c.gamma_wat, c.rsb_eff, c.rp_eff, c.pvt_corr, c.pb, c.bob, c.muob, c.t_cal, c.t_res)


def make_feed(c: Case, q_liq: float) -> Feed:
    """Поток unfpy для заданного дебита жидкости."""
    pb, bob, muob = cal_res(c)
    return _StandFeed(
        gamma_gas=c.gamma_gas,
        gamma_oil=c.gamma_oil,
        gamma_wat=c.gamma_wat,
        rsb_m3m3=c.rsb_eff,
        rp_m3m3=c.rp_eff,
        q_liq_sm3day=max(q_liq, 1e-6),
        fw_fr=c.fw / 100.0,
        pb_atma=pb if pb > 0 else -1.0,
        b_oilb_m3m3=bob if bob > 0 else -1.0,
        mu_oilb_cP=muob if muob > 0 else -1.0,
        t_res_C=c.t_res,
        pvt_correlation=c.pvt_corr,
    )


def bubble_point(c: Case) -> float:
    """Давление насыщения при пластовой температуре, атм."""
    f = make_feed(c, 1.0)
    f.calc(c.p_res, c.t_res)
    return float(f.pb_calc_atma)


# --------------------------------------------------------------------------------------
# Флюид: сводка и кривые свойств от давления
# --------------------------------------------------------------------------------------
T_STD = 20.0  # стандартная температура, °C
PB_UP = 1.0 + 1e-7  # считаем чуть выше давления насыщения: там газ растворен полностью, а свойства равны заданным при Pнас
RHO_AIR = 1.205  # плотность воздуха в стандартных условиях, кг/м3 (как в unfpy и Unifloc)


def fluid_summary(c: Case) -> dict:
    """Опорные свойства флюида: что задано, что получено по корреляции, состояние нефти в пласте."""
    f = make_feed(c, 1.0)
    f.calc(c.p_res, c.t_res)
    pb = float(f.pb_calc_atma)
    res = {'rs': float(f.rs_m3m3), 'bo': float(f.b_oil_m3m3), 'mu': float(f.mu_oil_cP), 'rho': float(f.rho_oil_rc_kgm3),
           'gas': float(f.gas_fraction_d), 'mu_dead': float(f.mu_deadoil_cP)}
    f.calc(pb * PB_UP, c.t_res)
    bob, muob, rho_ob = float(f.b_oil_m3m3), float(f.mu_oil_cP), float(f.rho_oil_rc_kgm3)
    f.calc(1.0, T_STD)
    mu_dead_std = float(f.mu_deadoil_cP)
    # то же без калибровок: чистая корреляция
    f0 = make_feed(Case.from_dict({**c.to_dict(), 'pb': 0, 'bob': 0, 'muob': 0}), 1.0)
    f0.calc(c.p_res, c.t_res)
    pb_corr = float(f0.pb_calc_atma)
    f0.calc(pb_corr * PB_UP, c.t_res)
    return {
        'pvt_set': PVT_SETS[c.pvt_corr],
        'rsb': c.rsb, 'rsb_eff': c.rsb_eff, 'rp_eff': c.rp_eff, 'rp_free': max(0.0, c.rp_eff - c.rsb_eff),
        'rp_user': c.rp > 0, 'pb_user': c.pb > 0, 'bob_user': c.bob > 0, 'muob_user': c.muob > 0,
        'pb': pb, 'pb_corr': pb_corr,
        # температура калибровки: значения pb, bob, muob выше даны при пластовой температуре, *_lab как заданы в лаборатории
        't_cal': c.t_cal if c.t_cal > 0 else c.t_res, 't_cal_user': cal_user(c), 'pb_lab': c.pb, 'bob_lab': c.bob, 'muob_lab': c.muob,
        'bob': bob, 'bob_corr': float(f0.b_oil_m3m3),
        'muob': muob, 'muob_corr': float(f0.mu_oil_cP),
        'rho_ob': rho_ob,
        'mu_dead_res': res['mu_dead'], 'mu_dead_std': mu_dead_std,
        'rs_res': res['rs'], 'bo_res': res['bo'], 'mu_res': res['mu'], 'rho_res': res['rho'], 'gas_res': res['gas'],
        'rho_gas_sc': c.gamma_gas * RHO_AIR,
        'saturated': c.p_res < pb - 0.05,
    }


PVT_KEYS = ('rs', 'bo', 'mu_o', 'mu_w', 'mu_g', 'rho_o', 'rho_w', 'rho_g', 'z', 'bg', 'gas')


def _pvt_curve(c: Case, t: float, p_max: float, n: int, feed: Feed | None = None) -> dict:
    """Свойства флюида от давления при температуре t. В сетку добавлено давление насыщения, чтобы излом был точным."""
    f = feed.clone() if feed is not None else make_feed(c, 1.0)  # feed задан: кривые для другого состава (после сепарации)
    f.calc(p_max, t)
    pb_t = float(f.pb_calc_atma)
    pb_t *= PB_UP
    ps = sorted(set([float(v) for v in np.linspace(1.0, p_max, n)] + ([pb_t] if 1.0 < pb_t < p_max else [])))
    out = {k: [] for k in PVT_KEYS}
    for p in ps:
        f.calc(p, t)
        out['rs'].append(float(f.rs_m3m3))
        out['bo'].append(float(f.b_oil_m3m3))
        out['mu_o'].append(float(f.mu_oil_cP))
        out['mu_w'].append(float(f.mu_wat_cP))
        out['mu_g'].append(float(f.mu_gas_cP))
        out['rho_o'].append(float(f.rho_oil_rc_kgm3))
        out['rho_w'].append(float(f.rho_wat_rc_kgm3))
        out['rho_g'].append(float(f.rho_gas_rc_kgm3))
        out['z'].append(float(f.z))
        out['bg'].append(float(f.b_gas_m3m3))
        out['gas'].append(float(f.gas_fraction_d))

    def p_at_gas(limit: float):
        """Давление, ниже которого свободного газа в потоке больше limit (доля). None, если такого нет."""
        g = out['gas']
        for i in range(len(ps) - 1, 0, -1):  # идем от высокого давления вниз до первого пересечения
            if g[i] <= limit < g[i - 1]:
                return ps[i] - (ps[i] - ps[i - 1]) * (limit - g[i]) / (g[i - 1] - g[i])
        return None

    i_pb = ps.index(pb_t) if pb_t in ps else None
    at_pb = None if i_pb is None else {k: out[k][i_pb] for k in PVT_KEYS}
    return {'t': t, 'p': ps, 'pb': pb_t, 'at_pb': at_pb, 'p_gas_limit': p_at_gas(gas_limit_frac(c.gas_model)),
            'p_gas_lock': p_at_gas(gas_lock_frac(c.gas_model)) if gas_lock_frac(c.gas_model) else None, **out}


T_CURVE_MIN, T_CURVE_MAX, T_CURVE_N = 0.0, 200.0, 7  # границы и число температур для семейства кривых


def _feed_summary(c: Case, feed: Feed) -> dict:
    """Опорные свойства для готового потока (состав после сепарации): те же ключи, что нужны плиткам вкладки «Флюид»."""
    f = feed.clone()
    f.calc(c.p_res, c.t_res)
    pb = float(f.pb_calc_atma)
    rho_res, mu_dead = float(f.rho_oil_rc_kgm3), float(f.mu_deadoil_cP)
    rsb, rp = float(f.rsb_m3m3), float(f.rp_m3m3)
    f.calc(pb * PB_UP, c.t_res)
    bob, muob = float(f.b_oil_m3m3), float(f.mu_oil_cP)
    f.calc(1.0, T_STD)
    return {'rsb_eff': rsb, 'rp_eff': max(rp, rsb), 'rp_free': max(0.0, rp - rsb), 'pb_user': False, 'bob_user': False, 'muob_user': False,
            'pb': pb, 'pb_corr': pb, 'bob': bob, 'bob_corr': bob, 'muob': muob, 'muob_corr': muob, 'mu_dead_res': mu_dead,
            'mu_dead_std': float(f.mu_deadoil_cP), 'rho_res': rho_res, 'rho_gas_sc': c.gamma_gas * RHO_AIR, 'saturated': c.p_res < pb - 0.05}


def _comp_after_sep(c: Case):
    """Поток после сепарации на приеме ЭЦН в рабочей точке: (поток, сведения) или (None, причина)."""
    ce = replace(c, lift='esp')
    r = solve_esp(ce)
    if r is None:
        return None, 'С этим насосом рабочей точки нет: скважина не работает, сепарации на приеме нет. Показан пластовый флюид.'
    up = r if '_feed_pump' in r else esp_chain_up(ce, r['q'], r['p_wf'])
    return up['_feed_pump'], {'q': r['q'], 'p_int': up['p_int'], 't_int': up['t_int'], 'k_tot': up['sep']['k_tot'], 'gas_before': up['sep']['gas_before'],
                              'gas_pump': up['sep']['gas_pump']}


def calc_pvt(c: Case, n: int = 70, temps: list | None = None, comp: bool = False, t2: float | None = None) -> dict:
    """Вкладка «Флюид»: кривые свойств от давления.

    comp=True: кривые строятся для состава после сепарации на приеме ЭЦН, кривые пластового флюида отдаются рядом для сравнения.

    temps не задан: две кривые, при пластовой температуре и при второй температуре t2 (по умолчанию стандартная, 20 °C).
    Вторая температура это параметр графика, а не температура на устье: от модели температуры и способа эксплуатации
    кривые не зависят. Свойства на устье этой скважины показывает вид «По пути системы» (calc_path).
    temps задан: по кривой на каждую температуру из списка.
    """
    summ = fluid_summary(c)
    p_max = max(120.0, math.ceil(max(c.p_res, summ['pb']) * 1.15 / 10.0) * 10.0)
    req = None
    if temps:
        req = sorted({round(max(T_CURVE_MIN, min(T_CURVE_MAX, float(t))), 1) for t in temps})[:T_CURVE_N]
        shown = sorted({t_pvt(c, t) for t in req})  # набор Маккейна: кривые ниже 16 °C совпали бы с кривой при 16 °C
        pairs = [(f't{i}', t) for i, t in enumerate(shown)]
    else:
        t2_req = T_STD if t2 is None else max(T_CURVE_MIN, min(T_CURVE_MAX, float(t2)))
        t_2 = t_pvt(c, t2_req)
        pairs = [('res', c.t_res)] + ([('t2', t_2)] if abs(t_2 - c.t_res) >= 1.0 else [])
    curves = []
    for tid, t in pairs:
        cu = _pvt_curve(c, t, p_max, n)
        cu['id'] = tid
        curves.append(cu)
    feed1, info = _comp_after_sep(c) if comp else (None, None)
    orig = curves
    if feed1 is not None:
        curves = []
        for tid, t in pairs:
            cu = _pvt_curve(c, t, p_max, n, feed1)
            cu['id'] = tid
            curves.append(cu)
    # опорная кривая при пластовой температуре: по ней пишутся пояснения, даже если ее нет среди показанных
    ref = next((cu for cu in curves if abs(cu['t'] - c.t_res) < 0.05), None) or _pvt_curve(c, c.t_res, p_max, n, feed1)
    res = {'mode': 'pvt', 'case': c.to_dict(), 'summary': summ, 'p_max': p_max, 'curves': curves, 'req_temps': req,
           'ref': {k: ref[k] for k in ('t', 'pb', 'p_gas_limit', 'p_gas_lock')},
           'gas_limit': gas_limit_frac(c.gas_model), 'gas_lock': gas_lock_frac(c.gas_model), 'gas_model': GAS_MODELS[c.gas_model],
           't2': None if temps else t2_req,
           't_clamped': c.pvt_corr == 1 and min(req or [t2_req]) < T_MCCAIN_MIN}
    res['messages'] = _messages_fluid(c, res)
    if comp and feed1 is None:
        res['comp'] = {'on': False}
        res['messages'].insert(0, {'level': 'warn', 'text': info})
    elif comp:
        s1 = _feed_summary(c, feed1)
        # пластовый флюид для сравнения: всегда одна кривая при пластовой температуре, чтобы не загромождать графики
        o_res = next((cu for cu in orig if abs(cu['t'] - c.t_res) < 0.05), None) or _pvt_curve(c, c.t_res, p_max, n)
        res['orig'] = {'curves': orig, 'res': o_res}
        res['comp'] = dict(info, on=True, summary=s1, rp0=summ['rp_eff'], rp1=s1['rp_eff'], pb0=summ['pb'], pb1=s1['pb'])
        same = abs(s1['rp_eff'] - summ['rp_eff']) < 0.5
        m = []
        if same:
            m.append({'level': 'info', 'text': f'На приеме ({_ru(info["p_int"], 0)} атм) свободного газа нет или он весь идет в насос: состав после сепарации '
                      'тот же, что в пласте, кривые совпадают.'})
        else:
            m.append({'level': 'info', 'text': f'Показан флюид, который идет в насос и по НКТ. На приеме ({_ru(info["p_int"], 0)} атм, {_ru(info["t_int"], 0)} °C) '
                      f'в затруб ушло {_ru(info["k_tot"] * 100, 0)}% свободного газа: газовый фактор стал {_ru(s1["rp_eff"], 0)} вместо {_ru(summ["rp_eff"], 0)} м³/м³, '
                      f'давление насыщения {_ru(s1["pb"], 0)} вместо {_ru(summ["pb"], 0)} атм. Серый пунктир: пластовый флюид при пластовой температуре.'})
            m.append({'level': 'info', 'text': f'Ниже давления на приеме ({_ru(info["p_int"], 0)} атм) в нефти растворено почти столько же газа, что и раньше: ушел только свободный газ. '
                      'Отличие в том, что выше нового давления насыщения растворяться больше нечему. Поэтому там нефть тяжелее, вязче и с меньшим объемным коэффициентом.'})
            m.append({'level': 'info', 'text': 'Свободного газа в этом потоке меньше при любом давлении: смотрите график «Свободный газ в потоке». '
                      'Параметры слева по-прежнему задают пластовый флюид, новый состав получается из рабочей точки скважины с ЭЦН (вкладка «Насос»).'})
        res['messages'] = m
    return res


DEC = '.'   # десятичный разделитель в сообщениях; в интерфейсе тот же знак задает DEC в web/chart.js


def _ru(v: float, d: int = 1) -> str:
    """Число для текста сообщений: с разделителем DEC."""
    return f'{v:.{d}f}'.replace('.', DEC)


def _messages_fluid(c: Case, res: dict) -> list:
    m = []
    s = res['summary']
    pb, pbc = s['pb'], s['pb_corr']
    if s['rp_user'] and c.rp < c.rsb:
        m.append({'level': 'warn', 'text': f'Газовый фактор {c.rp:.0f} м³/м³ меньше газосодержания {c.rsb:.0f}. Как в Unifloc, приоритет у замера: '
                                            f'газосодержание принято равным газовому фактору, {c.rp:.0f} м³/м³.'})
    elif s['rp_free'] > 0.5:
        m.append({'level': 'info', 'text': f'Газовый фактор {s["rp_eff"]:.0f} м³/м³ больше газосодержания {s["rsb_eff"]:.0f}: лишние {s["rp_free"]:.0f} м³ '
                                            'на кубометр нефти идут свободным газом при любом давлении. Так бывает при прорыве газа '
                                            'или когда пластовое давление уже ниже давления насыщения.'})
    if s['t_cal_user']:
        parts = []
        if s['pb_user']:
            parts.append(f'давление насыщения {_ru(s["pb_lab"], 0)} → {_ru(pb, 0)} атм')
        if s['bob_user']:
            parts.append(f'объемный коэффициент {_ru(s["bob_lab"], 3)} → {_ru(s["bob"], 3)}')
        if s['muob_user']:
            parts.append(f'вязкость {_ru(s["muob_lab"], 2)} → {_ru(s["muob"], 2)} сП')
        m.append({'level': 'info', 'text': f'Калибровка задана при {_ru(s["t_cal"], 0)} °C, пластовая температура {c.t_res:.0f} °C. К пластовой температуре '
                                            f'значения пересчитаны: {", ".join(parts)}. Пересчет идет по температурной зависимости корреляций '
                                            f'({s["pvt_set"]}), а не по замерам этой нефти: чем дальше температура калибровки от пластовой, тем он грубее.'})
    if not s['pb_user']:
        m.append({'level': 'info', 'text': f'Давление насыщения {pb:.0f} атм получено по корреляции ({s["pvt_set"]}) из газосодержания, плотностей '
                                            'нефти и газа и пластовой температуры. Если есть лабораторное значение, задайте его: кривые подстроятся.'})
    else:
        k = max(pb / pbc, pbc / pb) if pb > 0 and pbc > 0 else 1.0
        if k > 1.5:
            m.append({'level': 'warn', 'text': f'Заданное давление насыщения {pb:.0f} атм отличается от корреляции ({pbc:.0f} атм) в {_ru(k)} раза. '
                                                'Расчет пройдет, но такое расхождение встречается редко: проверьте газосодержание и плотности.'})
        else:
            m.append({'level': 'ok', 'text': f'Давление насыщения задано: {pb:.0f} атм{" при пластовой температуре" if s["t_cal_user"] else ""}, корреляция ({s["pvt_set"]}) давала {pbc:.0f}. '
                                              'Кривые газосодержания, объемного коэффициента и вязкости сдвинуты под заданное значение.'})
    if s['bob_user'] or s['muob_user']:
        parts = []
        if s['bob_user']:
            parts.append(f'объемный коэффициент {_ru(s["bob"], 2)} (корреляция {_ru(s["bob_corr"], 2)})')
        if s['muob_user']:
            parts.append(f'вязкость {_ru(s["muob"], 2)} сП (корреляция {_ru(s["muob_corr"], 2)})')
        m.append({'level': 'ok', 'text': ('При давлении насыщения и пластовой температуре после пересчета: ' if s['t_cal_user'] else 'При давлении насыщения заданы: ') + ', '.join(parts) + '.'})
    if s['saturated']:
        m.append({'level': 'warn', 'text': f'Пластовое давление {c.p_res:.0f} атм ниже давления насыщения {pb:.0f} атм: в пласте уже есть свободный газ, '
                                            f'в нефти растворено {s["rs_res"]:.0f} из {s["rsb_eff"]:.0f} м³/м³.'})
    else:
        m.append({'level': 'info', 'text': f'Пластовое давление выше давления насыщения на {c.p_res - pb:.0f} атм: нефть недонасыщена, весь газ растворен. '
                                            f'Свободный газ появится в потоке там, где давление упадет ниже {pb:.0f} атм.'})
    cu = res['ref']
    if cu['p_gas_limit'] is not None:
        m.append({'level': 'info', 'text': f'При {c.t_res:.0f} °C и обводненности {c.fw:.0f}% свободного газа в потоке не больше {gas_limit_frac(c.gas_model) * 100:.0f}%, '
                                            f'пока давление не ниже {cu["p_gas_limit"]:.0f} атм. Это ориентир для давления на приеме ЭЦН без сепарации газа.'})
    if res.get('t_clamped'):
        m.append({'level': 'warn', 'text': f'Набор Маккейна не считается ниже {T_MCCAIN_MIN:.0f} °C: в формуле плотности нефти температура '
                                            f'отсчитывается от 60 °F и возводится в дробную степень. Ниже {T_MCCAIN_MIN:.0f} °C свойства взяты '
                                            f'как при {T_MCCAIN_MIN:.0f} °C, и в расчете скважины тоже. Для холодного устья берите набор Стендинга.'})
    if s['muob'] >= 10.0:
        m.append({'level': 'warn', 'text': f'Вязкость нефти при давлении насыщения {s["muob"]:.0f} сП. Паспорт ЭЦН снят на воде: на такой жидкости '
                                            'напор и КПД будут заметно ниже.'})
    return m


# --------------------------------------------------------------------------------------
# IPR: композитный Вогель с обводненностью (перенос из unifloc_vba CReservoirVogel)
# --------------------------------------------------------------------------------------
def ipr_q(p_wf: float, p_res: float, pb: float, pi: float, fw_perc: float) -> float:
    """Дебит жидкости при заданном забойном давлении."""
    if p_wf >= p_res:
        return 0.0
    p_wf = max(p_wf, 0.0)
    pb = min(pb, p_res)
    qb = pi * (p_res - pb)
    wc = max(0.0, min(100.0, fw_perc))
    if wc >= 100.0 or p_wf >= pb or pb <= 0:
        return pi * (p_res - p_wf)
    fw = wc / 100.0
    fo = 1.0 - fw
    qo_max = qb + pi * pb / 1.8
    p_wfg = fw * (p_res - qo_max / pi)
    if p_wf > p_wfg:
        a = 1 + (p_wf - fw * p_res) / (0.125 * fo * pb)
        b = fw / (0.125 * fo * pb * pi)
        cc = 2 * a * b + 80.0 / (qo_max - qb)
        d = a * a - 80.0 * qb / (qo_max - qb) - 81.0
        if b == 0:
            return abs(d / cc)
        return (-cc + math.sqrt(cc * cc - 4 * b * b * d)) / (2 * b * b)
    cg = 0.001 * qo_max
    cd = fw * (cg / pi) + fo * 0.125 * pb * (-1 + math.sqrt(1 + 80 * (0.001 * qo_max / (qo_max - qb))))
    return (p_wfg - p_wf) / (cd / cg) + qo_max


def ipr_pwf(q: float, p_res: float, pb: float, pi: float, fw_perc: float) -> float:
    """Забойное давление при заданном дебите жидкости."""
    pb = min(pb, p_res)
    qb = pi * (p_res - pb)
    wc = max(0.0, min(100.0, fw_perc))
    if wc >= 100.0 or q <= qb or pb <= 0:
        return max(0.0, p_res - q / pi)
    fw = wc / 100.0
    fo = 1.0 - fw
    qo_max = qb + pi * pb / 1.8
    if q < qo_max:
        p = fw * (p_res - q / pi) + fo * 0.125 * pb * (-1 + math.sqrt(1 - 80 * ((q - qo_max) / (qo_max - qb))))
    else:
        cg = 0.001 * qo_max
        cd = fw * (cg / pi) + fo * 0.125 * pb * (-1 + math.sqrt(1 + 80 * (0.001 * qo_max / (qo_max - qb))))
        p = fw * (p_res - qo_max / pi) - (q - qo_max) * (cd / cg)
    return max(0.0, p)


# --------------------------------------------------------------------------------------
# Труба
# --------------------------------------------------------------------------------------
_UP_FLAG: bool | None = None
FAST_TRAJECTORY = True


def _detect_up_flag() -> bool:
    """Какой флаг flow_along_coord в этой версии unfpy соответствует потоку ВВЕРХ.

    В unifloc_vba поток вверх задается flow_along_coord=False, в unfpy 0.2.5 знак перепутан.
    Чтобы стенд не зависел от того, исправят это или нет, определяем опытным путем:
    при подъеме воды трение должно ДОБАВЛЯТЬ забойное давление.
    """
    res = {}
    for flag in (True, False):
        f = Feed(gamma_gas=0.7, gamma_oil=0.86, gamma_wat=1.0, rsb_m3m3=1.0, rp_m3m3=1.0,
                 q_liq_sm3day=800.0, fw_fr=1.0, t_res_C=20.0)
        p = Pipe()
        p.init_simple(1000.0, 62.0, 20.0, 20.0)
        p.fluid = f
        p.param.flow_along_coord = flag
        p.param.calc_along_coord = True
        res[flag] = p.calc_pipe(10.0, 20.0).p_atma
    return res[True] > res[False]


def up_flag() -> bool:
    global _UP_FLAG
    if _UP_FLAG is None:
        _UP_FLAG = _detect_up_flag()
    return _UP_FLAG


class TTab:
    """Температура по длине трубы таблицей: координата от верха трубы вниз. Передается вместо t_top (t_bot тогда не нужен)."""
    __slots__ = ('l', 't')

    def __init__(self, l, t):
        self.l = np.asarray(l, dtype=float)
        self.t = np.asarray(t, dtype=float)

    def at(self, l_m: float) -> float:
        return float(np.interp(l_m, self.l, self.t))

    @property
    def top(self) -> float:
        return float(self.t[0])

    @property
    def bot(self) -> float:
        return float(self.t[-1])


def _tfun(t_top, t_bot, length: float):
    """Температура по длине трубы: таблица или прямая от t_top до t_bot."""
    if isinstance(t_top, TTab):
        return t_top.at
    return lambda l_m: t_top + (t_bot - t_top) * l_m / length


def _make_pipe(feed: Feed, length: float, d_mm: float, t_top: float, t_bot: float, corr: int) -> Pipe:
    p = Pipe()
    p.init_simple(max(length, 0.0), d_mm, t_top, t_bot)
    p.fluid = feed
    p.param.flow_along_coord = up_flag()
    p.param.correlation = corr
    # Ускорение: для вертикальной трубы постоянного диаметра не нужна интерполяция траектории
    # на каждом шаге интегрирования (в unfpy она съедает больше половины времени расчета).
    tr = getattr(p, '_trajectory', None)
    if FAST_TRAJECTORY and tr is not None and all(hasattr(tr, a) for a in ('diam_m', 'angle_deg', 'h_abs_m')):
        d_m = d_mm / 1000.0
        tr.diam_m = lambda l_m: d_m
        tr.angle_deg = lambda l_m: 90.0
        tr.h_abs_m = lambda l_m: l_m
    return p


def _integrate(feed: Feed, length: float, d_mm: float, p0: float, t_top: float, t_bot: float, corr: int,
               down: bool, t_eval=None):
    """Интегрируем градиент давления unfpy (Pipe.calc_grad) вдоль вертикальной трубы.

    Координата l отсчитывается от верха трубы вниз, температура меняется линейно от t_top до t_bot.
    Шаги делает метод Рунге-Кутты 2(3) с контролем погрешности: это в 3-4 раза быстрее, чем Pipe.calc_pipe
    (там RK45 с шагом не больше 100 м), а расхождение с ним в среднем 0,1 атм.
    """
    tf = _tfun(t_top, t_bot, length)
    pipe = _make_pipe(feed, length, d_mm, tf(0.0), tf(length), corr)

    def rhs(l_m, y):
        if y[0] < 0.5:
            return [0.0]
        return [pipe.calc_grad(l_m, y[0], tf(l_m)).dp_dl]

    span = (0.0, length) if down else (length, 0.0)
    sol = solve_ivp(rhs, span, [p0], method='RK23', rtol=1e-3, atol=0.05, max_step=300.0, t_eval=t_eval)
    return sol, pipe


def _mass_rate(feed: Feed) -> float:
    """Массовый расход потока, кг/с."""
    return float(feed._mo_kgsec() + feed._mw_kgsec() + feed._mg_kgsec())


def heat_env(c: 'Case', h_pump: float | None = None, h_dyn: float | None = None, days: float | None = None) -> heat.Env:
    """Окружение для расчета температуры. Без насоса поток до устья идет по НКТ, а затруб считается заполненным газом."""
    return heat.Env(c.t_amb, c.t_res, c.h_perf, c.d_tub, c.d_cas, c.t_days if days is None else days, h_pump, h_dyn, props=c.heat_props)


def pipe_up_heat(feed: Feed, length: float, d_mm: float, p_bot: float, t_bot: float, corr: int, env: heat.Env,
                 h0: float = 0.0, n: int = 17) -> tuple:
    """Давление вверху трубы и температура по ее длине, когда внизу известны и давление, и температура.

    Поток идет вверх и обменивается теплом с породой (stand/heat.py). Давление и температура интегрируются вместе,
    по направлению потока: так же считает Unifloc VBA (CPipe.calc_dPipe_2d). h0 = глубина верха трубы.
    Возвращает (давление вверху или 0, если поток не доходит; TTab).
    """
    if length <= 0.1:
        return p_bot, TTab([0.0, 0.1], [t_bot, t_bot])
    pipe = _make_pipe(feed, length, d_mm, t_bot, t_bot, corr)
    w = [None]

    def rhs(l_m, y):
        p, t = y
        if p < 0.5:
            return [0.0, 0.0]
        g = pipe.calc_grad(l_m, p, t)  # после вызова feed посчитан при этих p и t
        if w[0] is None:
            w[0] = _mass_rate(feed)
        dpdl = float(g.dp_dl)
        vsg = float(g.v_sg_msec) if float(feed.gas_fraction_d) > 1e-9 else 0.0
        vm = float(g.v_sl_msec) + vsg
        return [dpdl, heat.dtdl(env, h0 + l_m, t, w[0], float(feed.cmix_JkgC()), float(feed.cJT_Katm()), dpdl, vm, -vsg / p * dpdl)]

    ls = np.linspace(length, 0.0, n)
    if p_bot <= P_MIN:
        return 0.0, TTab(ls[::-1], [t_bot] * n)
    sol = solve_ivp(rhs, (length, 0.0), [p_bot, t_bot], method='RK23', rtol=1e-3, atol=[0.05, 0.02], max_step=300.0, t_eval=ls)
    r = float(sol.y[0, -1])
    return (r if r > P_MIN else 0.0), TTab(ls[::-1], sol.y[1][::-1])


def pipe_down_heat(feed: Feed, length: float, d_mm: float, p_top, t_bot: float, corr: int, env: heat.Env, h0: float = 0.0) -> tuple:
    """Давление внизу трубы при известном давлении вверху, когда температура известна только внизу (поток вверх).

    Температуру можно считать только по потоку, а давление здесь задано с другого конца. Поэтому три шага:
    оценка температуры затухающей экспонентой -> давление внизу -> совместный расчет давления и температуры
    снизу вверх -> давление внизу с этой температурой. p_top: число или функция от температуры на устье
    (со штуцером давление перед ним зависит от температуры). Возвращает (давление внизу, TTab).
    """
    pt = (lambda t: p_top(t)) if callable(p_top) else (lambda t: p_top)
    f = feed.clone()
    f.calc(max(pt(t_bot), 1.0) + 0.03 * length, t_bot)
    hs, ts = heat.ramey(env, h0, h0 + length, t_bot, _mass_rate(f), float(f.cmix_JkgC()))
    tt = TTab([h - h0 for h in hs], ts)
    p_bot = pipe_down(feed, length, d_mm, pt(tt.top), tt, None, corr)
    _, tt = pipe_up_heat(feed, length, d_mm, p_bot, t_bot, corr, env, h0)
    return pipe_down(feed, length, d_mm, pt(tt.top), tt, None, corr), tt


def pipe_down(feed: Feed, length: float, d_mm: float, p_top: float, t_top: float, t_bot: float, corr: int) -> float:
    """Давление внизу трубы при известном давлении вверху (поток вверх)."""
    if length <= 0.1:
        return p_top
    sol, _ = _integrate(feed, length, d_mm, p_top, t_top, t_bot, corr, down=True)
    return float(sol.y[0, -1])


def pipe_up(feed: Feed, length: float, d_mm: float, p_bot: float, t_top: float, t_bot: float, corr: int) -> float:
    """Давление вверху трубы при известном давлении внизу (поток вверх). 0 = не доходит."""
    if length <= 0.1:
        return p_bot
    if p_bot <= P_MIN:
        return 0.0
    sol, _ = _integrate(feed, length, d_mm, p_bot, t_top, t_bot, corr, down=False)
    r = float(sol.y[0, -1])
    return r if r > P_MIN else 0.0


MAP_X = (-2.0, 2.0, 72)  # карта режимов: приведенная скорость газа, lg(м/с) от и до, число ячеек
MAP_Y = (-3.0, 1.0, 60)  # приведенная скорость жидкости


def flow_map(pipe: Pipe, feed: Feed, corr: int, d_mm: float, p: float, t: float) -> dict | None:
    """Карта режимов течения в координатах «скорость газа, скорость жидкости» для свойств флюида при p и t.

    Режим в каждой ячейке определяет та же функция градиента unfpy, что считает ствол (отдельной формулы границ нет).
    """
    if corr not in (0, 1):
        return None
    g = pipe.calc_grad(0.0, max(p, 1.0), t)  # после вызова feed посчитан при p и t
    kw = dict(d_m=d_mm / 1000.0, theta_deg=float(g.theta_deg), eps_m=float(g.roughness_m), mu_liq_cp=float(pipe._mu_liq_cP()),
              mu_gas_cp=float(feed.mu_gas_cP), sigma_l_Nm=float(feed.sigma_liq_Nm), rho_liq_kgm3=float(feed.rho_liq_rc_kgm3),
              rho_gas_kgm3=float(feed.rho_gas_rc_kgm3), p_atma=float(max(p, 1.0)), calibr_grav=1.0, calibr_fric=1.0)
    k_q = math.pi * (d_mm / 1000.0) ** 2 / 4.0 * 86400.0
    (x0, x1, nx), (y0, y1, ny) = MAP_X, MAP_Y
    codes, cells = [], []
    for iy in range(ny):
        vsl = 10 ** (y0 + (y1 - y0) * (iy + 0.5) / ny)
        row = []
        for ix in range(nx):
            vsg = 10 ** (x0 + (x1 - x0) * (ix + 0.5) / nx)
            try:
                code = _regime_code(corr, float(tuple(calc_gradient(corr, ql_rcm3day=vsl * k_q, qg_rcm3day=vsg * k_q, **kw))[7]), 1.0)
            except Exception:
                code = 'na'
            if code not in codes:
                codes.append(code)
            row.append(codes.index(code))
        cells.append(row)
    # подпись области: ячейка этой области, ближайшая к ее центру тяжести
    labels = []
    for k, code in enumerate(codes):
        pts = [(ix, iy) for iy in range(ny) for ix in range(nx) if cells[iy][ix] == k]
        if len(pts) < 12:
            continue
        cx, cy = sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)
        ix, iy = min(pts, key=lambda q: (q[0] - cx) ** 2 + (q[1] - cy) ** 2)
        labels.append({'name': REGIMES[code][0], 'color': REGIMES[code][1], 'x': x0 + (x1 - x0) * (ix + 0.5) / nx, 'y': y0 + (y1 - y0) * (iy + 0.5) / ny})
    return {'x0': x0, 'x1': x1, 'nx': nx, 'y0': y0, 'y1': y1, 'ny': ny, 'cells': cells, 'codes': codes,
            'legend': [{'code': c, 'name': REGIMES[c][0], 'color': REGIMES[c][1]} for c in codes], 'labels': labels,
            'p': float(p), 't': float(t), 'd': float(d_mm)}


def _vertical_flow(pipe: Pipe, feed: Feed, d_mm: float, ls, ps: list, tf) -> list:
    """Режимы вертикального потока для схемы скважины: участки [код, верх, низ] от верха трубы.

    Давление берется из готового профиля (какой бы корреляцией он ни посчитан), режим на каждой глубине определяет модель Ансари:
    у Беггса-Брилла карта для горизонтальной трубы, а Хагедорн-Браун режимы не различает. На результат расчета не влияет.
    """
    def code(l_m: float) -> str:
        p = max(float(np.interp(l_m, ls, ps)), 1.0)
        g = pipe.calc_grad(float(l_m), p, tf(l_m))
        gf = float(feed.gas_fraction_d)
        if gf <= 1e-6:
            return 'liq'
        try:
            r = calc_gradient(1, ql_rcm3day=float(feed.q_liq_rcm3day), qg_rcm3day=float(feed.q_gas_rcm3day), d_m=d_mm / 1000.0,
                              theta_deg=float(g.theta_deg), eps_m=float(g.roughness_m), mu_liq_cp=float(pipe._mu_liq_cP()),
                              mu_gas_cp=float(feed.mu_gas_cP), sigma_l_Nm=float(feed.sigma_liq_Nm), rho_liq_kgm3=float(feed.rho_liq_rc_kgm3),
                              rho_gas_kgm3=float(feed.rho_gas_rc_kgm3), p_atma=p, calibr_grav=1.0, calibr_fric=1.0)
            return _regime_code(1, float(tuple(r)[7]), gf)
        except Exception:
            return 'na'

    ls = [float(v) for v in ls]
    segs, prev = [], None
    for i, l_m in enumerate(ls):
        cur = code(l_m)
        if prev is None:
            segs.append([cur, l_m, ls[-1]])
        elif cur != prev:
            a, b = ls[i - 1], l_m  # граница между точками профиля: уточняем делением пополам
            for _ in range(5):
                mid = 0.5 * (a + b)
                if code(mid) == prev:
                    a = mid
                else:
                    b = mid
            segs[-1][2] = 0.5 * (a + b)
            segs.append([cur, segs[-1][2], ls[-1]])
        prev = cur
    # участки короче 1,5% трубы на схеме не видны: отдаем их соседу
    out = []
    for s in segs:
        if out and (s[2] - s[1] < 0.015 * ls[-1] or s[0] == out[-1][0]):
            out[-1][2] = s[2]
        else:
            out.append(s)
    return out


def pipe_profile(feed: Feed, length: float, d_mm: float, p_top: float, t_top: float, t_bot: float, corr: int,
                 n: int = 25, with_map: bool = False) -> dict:
    """Профиль давления сверху вниз: списки глубины (от верха трубы), давления, доли газа и т.д."""
    ls = np.linspace(0.0, length, n)
    sol, pipe = _integrate(feed, length, d_mm, p_top, t_top, t_bot, corr, down=True, t_eval=ls)
    ps = [float(v) for v in sol.y[0]]
    out = {k: [] for k in ('gas', 'hl', 't', 'fpat', 'vsl', 'vsg', 'dpg', 'dpf', 'rho', 'rho_ns', 'q_liq', 'q_gas', 'rs')}
    tf = _tfun(t_top, t_bot, length)
    for l_m, p in zip(ls, ps):
        t = tf(l_m)
        g = pipe.calc_grad(float(l_m), max(p, 1.0), t)  # после вызова feed посчитан при этих p и t
        gf = float(feed.gas_fraction_d)
        hl = min(1.0, max(0.0, float(g.h_l_d))) if gf > 1e-9 else 1.0
        rl, rg = float(feed.rho_liq_rc_kgm3), float(feed.rho_gas_rc_kgm3)
        out['gas'].append(gf)
        out['hl'].append(hl)
        out['t'].append(float(t))
        out['fpat'].append(_regime_code(corr, float(g.fpat), gf))
        out['vsl'].append(float(g.v_sl_msec))
        out['vsg'].append(float(g.v_sg_msec) if gf > 1e-9 else 0.0)
        out['dpg'].append(float(g.dpdl_g_atmm) * 100.0)  # атм на 100 м
        out['dpf'].append(float(g.dpdl_f_atmm) * 100.0)
        out['rho'].append(rl * hl + rg * (1.0 - hl))       # с учетом проскальзывания газа
        out['rho_ns'].append(rl * (1.0 - gf) + rg * gf)    # если бы газ шел со скоростью жидкости
        out['q_liq'].append(float(feed.q_liq_rcm3day))
        out['q_gas'].append(float(feed.q_gas_rcm3day))
        out['rs'].append(float(feed.rs_m3m3))
    out.update({'l': [float(v) for v in ls], 'p': ps})
    out['flow'] = _vertical_flow(pipe, feed, d_mm, ls, ps, tf)
    if with_map:
        out['map'] = flow_map(pipe, feed, corr, d_mm, ps[0], tf(0.0))
    return out


# Режимы течения. У Беггса-Брилла это карта для горизонтальной трубы (по ней выбирается формула для доли жидкости),
# у Ансари настоящие режимы вертикального потока, Хагедорн-Браун режимы не различает.
REGIMES = {
    'liq': ('без свободного газа', '#2459c9'),
    'bb0': ('расслоенный', '#7ab648'), 'bb1': ('прерывистый', '#e0a100'), 'bb2': ('распределенный', '#22a39f'), 'bb3': ('переходный', '#8e2f8a'),
    'an102': ('пузырьковый', '#22a39f'), 'an104': ('дисперсно-пузырьковый', '#2d8fd2'), 'an103': ('пробковый', '#e0a100'),
    'an105': ('кольцевой', '#c9352b'), 'an101': ('газ', '#c9352b'),
    'na': ('не определен', '#8b96a3'),
}


def _regime_code(corr: int, fpat: float, gas_frac: float) -> str:
    if gas_frac <= 1e-6:
        return 'liq'
    k = int(round(fpat))
    if corr == 0:
        return f'bb{k}' if f'bb{k}' in REGIMES else 'na'
    if corr == 1:
        return 'liq' if k == 100 else (f'an{k}' if f'an{k}' in REGIMES else 'na')
    return 'na'


def _profile_extras(c: Case, prof: dict) -> None:
    """Дополняет профиль по стволу: участки с одним режимом течения, линия температуры без нагрева, пояснения."""
    h, fp = prof['h'], prof['fpat']
    nt = prof.get('n_tub') or 0
    # участки с одним режимом (граница посередине между точками; на насосе граница по глубине насоса)
    segs = []
    for i, code in enumerate(fp):
        new_sec = nt and i == nt
        if segs and segs[-1]['code'] == code and not new_sec:
            continue
        top = 0.0 if i == 0 else (h[i] if new_sec else 0.5 * (h[i - 1] + h[i]))
        if segs:
            segs[-1]['h1'] = top
        segs.append({'code': code, 'name': REGIMES[code][0], 'color': REGIMES[code][1], 'h0': top, 'h1': h[-1]})
    has_reg = c.corr in (0, 1)
    prof['regimes'] = segs if has_reg else []
    prof['regime_src'] = {0: 'карта Беггса-Брилла', 1: 'Ансари'}.get(c.corr, '')
    prof['flow'] = [{'code': k, 'name': REGIMES[k][0], 'color': REGIMES[k][1], 'h0': a, 'h1': b} for k, a, b in prof.get('flow') or []]
    prof['t_line'] = {'h': [0.0, c.h_perf], 't': [c.t_top, c.t_res]}
    prof['t_calc'] = c.t_model == 1
    notes = []
    # где есть свободный газ
    gas_iv = []
    for sg in segs:
        if sg['code'] != 'liq':
            if gas_iv and abs(gas_iv[-1][1] - sg['h0']) < 1e-6:
                gas_iv[-1][1] = sg['h1']
            else:
                gas_iv.append([sg['h0'], sg['h1']])
    rnd = lambda v: int(round(v / 10.0) * 10)  # noqa: E731
    if not gas_iv:
        notes.append({'level': 'ok', 'text': 'Свободного газа в потоке нет: давление по всему стволу выше давления насыщения, течет одна жидкость.'})
    elif len(gas_iv) == 1 and gas_iv[0][0] < 1e-6 and gas_iv[0][1] >= h[-1] - 1e-6:
        notes.append({'level': 'info', 'text': f'Свободный газ есть по всему стволу, от забоя до устья: на устье он занимает {prof["gas"][0] * 100:.0f}% объема потока.'})
    else:
        txt = ' и '.join(f'{rnd(a)}–{rnd(b)} м' for a, b in gas_iv)
        notes.append({'level': 'info', 'text': f'Свободный газ в потоке есть на глубинах примерно {txt}, на остальных участках давление выше давления насыщения. '
                                               f'На устье газ занимает {prof["gas"][0] * 100:.0f}% объема потока.'})
    if has_reg and any(sg['code'] != 'liq' for sg in segs):
        chain = ', '.join(f'{sg["name"]} ({rnd(sg["h0"])}–{rnd(sg["h1"])} м)' for sg in segs)
        tail = (' Это карта для горизонтальной трубы: по ней корреляция выбирает формулу для доли жидкости, а не описывает картину в вертикальном стволе.'
                if c.corr == 0 else '')
        notes.append({'level': 'info', 'text': f'Режим течения сверху вниз ({prof["regime_src"]}): {chain}.{tail}'})
    elif not has_reg:
        notes.append({'level': 'info', 'text': 'Корреляция Хагедорна-Брауна режимы течения не различает. Чтобы увидеть режимы, выберите Ансари или Беггса-Брилла.'})
    # из чего складывается перепад
    hh = np.array(h)
    secs = [(0, nt), (nt, len(h))] if nt else [(0, len(h))]
    area = lambda y, a, b: float(np.sum(0.5 * (np.array(y[a + 1:b]) + np.array(y[a:b - 1])) * np.diff(hh[a:b]))) / 100.0  # noqa: E731
    dg = sum(area(prof['dpg'], a, b) for a, b in secs)
    df = sum(area(prof['dpf'], a, b) for a, b in secs)
    if dg + df > 0:
        notes.append({'level': 'info', 'text': f'Перепад давления по стволу: вес столба смеси {dg:.0f} атм, трение {_ru(df, 1)} атм ({"меньше 1" if df / (dg + df) < 0.01 else format(df / (dg + df) * 100, ".0f")}%).'})
    g0, hl0 = prof['gas'][0], prof['hl'][0]
    if g0 > 0.02 and (g0 - (1.0 - hl0)) > 0.03:
        notes.append({'level': 'info', 'text': f'Проскальзывание: на устье газ составляет {g0 * 100:.0f}% расхода, но занимает только {(1 - hl0) * 100:.0f}% сечения, '
                                               'потому что всплывает быстрее жидкости. Из-за этого столб тяжелее, чем по расходной доле.'})
    if c.t_model == 1:
        txt = (f'Температура флюида рассчитана по теплообмену с породой (модель с вкладки «Температура»): на устье {prof["t"][0]:.0f} °C '
               f'при температуре породы у поверхности {c.t_amb:.0f} °C.')
        d_res = prof['t'][-1] - c.t_res
        if abs(d_res) >= 0.1:
            txt += f' На забое {prof["t"][-1]:.0f} °C: на пути по пласту поток {"нагрелся" if d_res > 0 else "остыл"} на {_ru(abs(d_res))} °C (падение давления на депрессии).'
        if nt:
            txt += f' В насосе поток нагревается на {prof["t"][nt - 1] - prof["t"][nt]:.1f} °C.'
        notes.append({'level': 'info', 'text': txt})
    elif nt:
        dt = prof['t'][nt - 1] - prof['t'][nt]
        notes.append({'level': 'info', 'text': 'Температура флюида не рассчитывается: она принята линейной между пластовой и устьевой. '
                                               f'В насосе поток нагревается на {dt:.1f} °C, выше насоса линия сдвинута на эту величину.'})
    else:
        notes.append({'level': 'info', 'text': 'Температура флюида не рассчитывается: она принята линейной между пластовой и устьевой (температура на устье задается на вкладке «Температура»).'})
    prof['notes'] = notes
    mp = prof.get('map')
    if mp:
        last = nt if nt else len(h)
        idx = [i for i in range(last) if prof['vsg'][i] > 1e-6 and fp[i] != 'liq']
        tr = {'h': [h[i] for i in idx], 'vsg': [prof['vsg'][i] for i in idx], 'vsl': [prof['vsl'][i] for i in idx],
              'p': [prof['p'][i] for i in idx], 'name': [REGIMES[fp[i]][0] for i in idx], 'color': [REGIMES[fp[i]][1] for i in idx]}
        # сколько точек ствола по местным свойствам попадают в другой режим, чем показывает фон (он построен для устья)
        cell = lambda v, a, b, n: min(n - 1, max(0, int((math.log10(max(v, 1e-12)) - a) / (b - a) * n)))  # noqa: E731
        other = sum(1 for i in idx if mp['codes'][mp['cells'][cell(prof['vsl'][i], mp['y0'], mp['y1'], mp['ny'])][cell(prof['vsg'][i], mp['x0'], mp['x1'], mp['nx'])]] != fp[i])
        tr['other'] = other
        mp['track'] = tr
        mp['src'] = prof['regime_src']
        mp['below_pump'] = bool(nt)


# --------------------------------------------------------------------------------------
# Фонтан: узловой анализ на забое
# --------------------------------------------------------------------------------------
CHOKE_PIPE_MM = 70.0  # диаметр трубы до и после штуцера, мм (как в примере Unifloc ex040)


def choke_state(c: Case, q: float, feed: Feed | None = None, d_mm: float | None = None, t_wh: float | None = None) -> dict:
    """Штуцер при дебите q: давление до него (буферное) при линейном давлении c.p_line и режим истечения."""
    d = c.choke_d if d_mm is None else d_mm
    t_wh = c.t_wh_set if t_wh is None else t_wh
    f = (feed if feed is not None else make_feed(c, q)).clone()
    try:
        ch = choke_mod.Choke(f, d, CHOKE_PIPE_MM)
        p = float(ch.p_buf(c.p_line, t_wh))
        if not math.isfinite(p):
            raise ValueError('p_buf')
        return {'p_buf': p, 'critical': bool(ch.critical), 'q_max': float(ch.q_liq_max), 'ratio_crit': float(ch.p_ratio_crit),
                'v_sonic': float(ch.sonic_vel_msec), 't_throat': float(ch.t_throat_C)}
    except Exception:
        return {'p_buf': choke_mod.P_MAX, 'critical': True, 'q_max': 0.0, 'ratio_crit': 0.0, 'v_sonic': 0.0, 't_throat': t_wh}


def wh_pressure(c: Case, q: float, feed: Feed | None = None, t_wh: float | None = None) -> float:
    """Давление на устье: заданное числом или, если стоит штуцер, буферное давление перед ним при дебите q."""
    if c.choke_d <= 0:
        return c.p_wh
    return choke_state(c, q, feed, t_wh=t_wh)['p_buf']


DT_RES_MAX = 15.0  # предел изменения температуры на депрессии, °C (защита от крайних режимов)


def t_inflow(c: Case, q: float, pb: float | None = None) -> float:
    """Температура флюида на забое при дебите q.

    В расчетной модели флюид на пути по пласту меняет температуру из-за падения давления (эффект Джоуля-Томсона):
    T = Tпл + (Pпл - Pзаб) * Cj, где Cj считается при забойном давлении. Это функция calc_t_fluid_C класса
    CReservoirVogel из Unifloc VBA. Забойное давление берется с кривой притока для дебита q. Жидкость греется,
    свободный газ охлаждается. В линейной модели температура на забое равна пластовой.
    """
    if c.t_model != 1:
        return c.t_res
    pb = bubble_point(c) if pb is None else pb
    p_wf = max(ipr_pwf(q, c.p_res, pb, c.pi, c.fw), P_MIN + 1.0)
    if p_wf >= c.p_res:
        return c.t_res
    f = make_feed(c, q)
    f.calc(p_wf, c.t_res)
    dt = (c.p_res - p_wf) * float(f.cJT_Katm())
    if not math.isfinite(dt):
        return c.t_res
    return c.t_res + max(-DT_RES_MAX, min(DT_RES_MAX, dt))


def nat_heat(c: Case, q: float) -> dict:
    """Фонтан с расчетной температурой: забойное давление для дебита q и температура по стволу."""
    t_wf = t_inflow(c, q)
    p_wf, tt = pipe_down_heat(make_feed(c, q), c.h_perf, c.d_tub, lambda t: wh_pressure(c, q, t_wh=t), t_wf, c.corr, heat_env(c))
    return {'p_wf': p_wf, 'tt': tt, 't_wh': tt.top, 't_wf': t_wf}


def vlp_natural(c: Case, q: float) -> float:
    """Требуемое забойное давление для подъема дебита q по НКТ до устья с давлением p_wh."""
    if c.t_model == 1:
        return nat_heat(c, q)['p_wf']
    return pipe_down(make_feed(c, q), c.h_perf, c.d_tub, wh_pressure(c, q), c.t_wh_set, c.t_res, c.corr)


def rate_grid(q_max: float, n: int = 24) -> np.ndarray:
    """Сетка дебитов, сгущенная к малым значениям (там у VLP самое интересное)."""
    x = np.linspace(0.0, 1.0, n + 1)[1:]
    x = 0.025 + (1.0 - 0.025) * x**1.6
    return np.round(q_max * x, 4)


def _roots(qs, fs, func):
    """Все смены знака f на сетке, уточненные методом Брента. Возвращает [(q, наклон_знак)]."""
    out = []
    for i in range(len(qs) - 1):
        a, b = fs[i], fs[i + 1]
        if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
            continue
        if a == 0.0:
            out.append((float(qs[i]), 1 if b > 0 else -1))
        elif a * b < 0:
            try:
                q = brentq(func, qs[i], qs[i + 1], xtol=max(2e-3, 3e-4 * qs[i + 1]), rtol=1e-6, maxiter=40)
            except Exception:
                q = qs[i] + (qs[i + 1] - qs[i]) * abs(a) / (abs(a) + abs(b))
            out.append((float(q), 1 if b > a else -1))
    return out


def calc_natural(c: Case, n: int = 24, with_profile: bool = True) -> dict:
    pb = bubble_point(c)
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    qs = rate_grid(q_aof, n)
    ipr = [ipr_pwf(q, c.p_res, pb, c.pi, c.fw) for q in qs]
    vlp = [vlp_natural(c, q) for q in qs]

    def f(q):
        return vlp_natural(c, q) - ipr_pwf(q, c.p_res, pb, c.pi, c.fw)

    fs = [v - i for v, i in zip(vlp, ipr)]
    points = []
    for q, sgn in _roots(qs, fs, f):
        points.append({'q': q, 'p_wf': ipr_pwf(q, c.p_res, pb, c.pi, c.fw), 'stable': sgn > 0})
    stable = [p for p in points if p['stable']]
    # если VLP ниже IPR уже на первой точке сетки, устойчивая точка одна и она найдена;
    # если VLP всюду выше IPR, скважина не фонтанирует
    op = max(stable, key=lambda p: p['q']) if stable else None

    res = {
        'mode': 'natural',
        'case': c.to_dict(),
        'pb': pb,
        'q_aof': q_aof,
        'curves': {
            'q': [float(v) for v in qs],
            'ipr': [float(v) for v in ipr],
            'vlp': [float(v) for v in vlp],
            'ipr_full': _ipr_curve(c, pb, q_aof),
        },
        'ipr_knee': ipr_knee(c, pb),
        'points': points,
        'op': None,
        'profile': None,
        'messages': [],
    }
    if op:
        q = op['q']
        fw = c.fw / 100.0
        res['op'] = {
            'q_liq': q,
            'q_oil': q * (1 - fw),
            'q_wat': q * fw,
            'q_gas': q * (1 - fw) * c.rp_eff,
            'p_wf': op['p_wf'],
            'drawdown': c.p_res - op['p_wf'],
            'q_rel': q / q_aof if q_aof > 0 else 0.0,
        }
        t_top = nat_heat(c, q)['tt'] if c.t_model == 1 else c.t_wh_set
        t_wh = t_top.top if c.t_model == 1 else c.t_wh_set
        res['op']['t_wh'] = t_wh
        res['op']['t_wf'] = t_inflow(c, q, pb)
        if with_profile:
            pr = pipe_profile(make_feed(c, q), c.h_perf, c.d_tub, wh_pressure(c, q, t_wh=t_wh if c.t_model == 1 else None),
                              t_top, c.t_res, c.corr, n=41, with_map=True)
            res['profile'] = {'h': pr.pop('l'), **pr}
            _profile_extras(c, res['profile'])
    res['messages'] = _messages_natural(c, res)
    return res


def ipr_knee(c: Case, pb: float) -> dict | None:
    """Точка, где у IPR с водой кончается «нефтяная» часть Вогеля и начинается прямой хвост.

    В методе Брауна (он же в unifloc_vba) приток обводненной скважины складывается из воды (прямая)
    и нефти (Вогель). Нефть выходит на максимум при забойном давлении p_wfg > 0, дальше до нуля кривую
    продолжают прямой с тем же наклоном. При обводненности 0 этой точки нет.
    """
    fw = c.fw / 100.0
    pbe = min(pb, c.p_res)
    if fw <= 0.0 or fw >= 1.0 or pbe <= 0:
        return None
    qo_max = c.pi * (c.p_res - pbe) + c.pi * pbe / 1.8
    p_wfg = fw * (c.p_res - qo_max / c.pi)
    if p_wfg < 0.5:
        return None
    return {'q': float(qo_max), 'p': float(p_wfg)}


def _ipr_curve(c: Case, pb: float, q_aof: float, n: int = 60) -> dict:
    """IPR для рисования: точки равномерно и по дебиту, и по давлению, чтобы изгибы выглядели плавно."""
    qs = set(float(v) for v in np.linspace(0.0, q_aof, n + 1))
    qs |= set(float(ipr_q(p, c.p_res, pb, c.pi, c.fw)) for p in np.linspace(c.p_res, 0.0, n + 1))
    knee = ipr_knee(c, pb)
    if knee:
        qs.add(knee['q'])
    qs = sorted(q for q in qs if 0.0 <= q <= q_aof)
    return {'q': qs, 'p': [float(ipr_pwf(q, c.p_res, pb, c.pi, c.fw)) for q in qs]}


def _knee_message(res: dict) -> list:
    k, op = res.get('ipr_knee'), res.get('op')
    if k and op and op['q_liq'] > k['q']:
        return [{'level': 'info', 'text': f'Рабочая точка на прямом хвосте IPR (забойное ниже {k["p"]:.0f} атм). В методе Брауна для обводненной '
                                          'скважины нефтяная часть притока здесь уже на максимуме, и кривую до нуля продолжают прямой.'}]
    return []


def _messages_natural(c: Case, res: dict) -> list:
    m = []
    op = res['op']
    pb = res['pb']
    if op is None:
        m.append({'level': 'bad', 'text': 'Скважина не фонтанирует: кривая лифта (VLP) всюду выше кривой притока (IPR). '
                                           'Пластовой энергии не хватает, чтобы поднять жидкость до устья. Нужен механизированный способ.'})
    else:
        if len([p for p in res['points'] if not p['stable']]) > 0:
            m.append({'level': 'warn', 'text': 'У кривых две точки пересечения. Левая неустойчива: любое возмущение уводит '
                                                'скважину либо в остановку, либо в правую (рабочую) точку.'})
        if op['p_wf'] < pb:
            m.append({'level': 'info', 'text': f'Забойное давление ({op["p_wf"]:.0f} атм) ниже давления насыщения ({pb:.0f} атм): '
                                                'газ выделяется уже в пласте, приток описывается кривой Вогеля, а не прямой.'})
        if op['q_rel'] < 0.25:
            m.append({'level': 'info', 'text': 'Скважина отдает меньше четверти потенциала (AOF). Запас по депрессии большой: '
                                                'есть смысл подумать о снижении забойного давления.'})
    if c.p_res < pb:
        m.append({'level': 'info', 'text': 'Пластовое давление ниже давления насыщения: в пласте уже есть свободный газ.'})
    return m + _knee_message(res)


# --------------------------------------------------------------------------------------
# ЭЦН
# --------------------------------------------------------------------------------------
_REPO: EquipmentRepository | None = None
MOTOR_EFF = 0.85  # принятый КПД ПЭД + кабеля + СУ для оценки потребляемой мощности
MAX_PUMP_DT = 40.0  # предел нагрева потока в насосе, °C
GAS_LIMIT = 0.25  # допустимая доля свободного газа на приеме насоса без газосепаратора
# Срыв подачи по газу. В unfpy (и в unifloc_vba) напор умножается на -9*b^2 + 0.6*b + 1, где b = доля газа.
# При b > 0,368 множитель отрицательный, и вместо напора подставляется штраф 20 м * множитель на ступень.
# Давление по ступеням быстро падает, газ расширяется, штраф растет: насос из сотен ступеней «съедает»
# все давление на приеме. То есть по модели за этим пределом насос не просто не качает, а запирает поток.
GAS_LOCK = (0.6 + math.sqrt(0.6 ** 2 + 36.0)) / 18.0


# Характеристика насоса между паспортными точками.
# В Unifloc VBA это crv_interpolation(rate_points, head_points, q, 2), где 2 = тип интерполяции «сплайн Акимы»:
# кривая проходит через паспортные точки. В unfpy двойку прочитали как степень полинома и через все точки
# проводят одну параболу методом наименьших квадратов: в рабочей зоне напор уходит от паспорта на 3% в среднем
# и до 14% у крупных типоразмеров. Стенд подменяет функцию на сплайн Акимы в том виде, как он построен
# в alglib внутри надстройки (Spline1DBuildAkima), поэтому результаты сходятся с Excel (см. tests/check.py).
_CRV_CACHE: dict = {}


def _diff3(t: float, x0: float, f0: float, x1: float, f1: float, x2: float, f2: float) -> float:
    """Производная в точке t параболы через три точки (DiffThreePoint из alglib)."""
    t, x1, x2 = t - x0, x1 - x0, x2 - x0
    a = (f2 - f0 - x2 / x1 * (f1 - f0)) / (x2 * x2 - x1 * x2)
    b = (f1 - f0 - a * x1 * x1) / x1
    return 2.0 * a * t + b


def _akima(x: np.ndarray, y: np.ndarray):
    n = len(x)
    if n < 6:  # в надстройке сплайн Акимы строится только при шести точках и больше
        return lambda v: float(np.interp(v, x, y))
    diff = (y[1:] - y[:-1]) / (x[1:] - x[:-1])
    w = np.zeros(n - 1)
    w[1:] = np.abs(diff[1:] - diff[:-1])
    d = np.zeros(n)
    for i in range(2, n - 2):
        if abs(w[i - 1]) + abs(w[i + 1]) != 0.0:
            d[i] = (w[i + 1] * diff[i - 1] + w[i - 1] * diff[i]) / (w[i + 1] + w[i - 1])
        else:
            d[i] = ((x[i + 1] - x[i]) * diff[i - 1] + (x[i] - x[i - 1]) * diff[i]) / (x[i + 1] - x[i - 1])
    d[0] = _diff3(x[0], x[0], y[0], x[1], y[1], x[2], y[2])
    d[1] = _diff3(x[1], x[0], y[0], x[1], y[1], x[2], y[2])
    d[n - 2] = _diff3(x[n - 2], x[n - 3], y[n - 3], x[n - 2], y[n - 2], x[n - 1], y[n - 1])
    d[n - 1] = _diff3(x[n - 1], x[n - 3], y[n - 3], x[n - 2], y[n - 2], x[n - 1], y[n - 1])
    sp = CubicHermiteSpline(x, y, d)
    return lambda v: float(sp(v))


def crv_akima(x_points, y_points, x_val: float, kind: int = 2) -> float:
    """Замена unfpy.esp.pump.crv_interpolation: сплайн Акимы через паспортные точки."""
    x = np.asarray(x_points, dtype=float)
    y = np.asarray(y_points, dtype=float)
    key = (x.tobytes(), y.tobytes())
    f = _CRV_CACHE.get(key)
    if f is None:
        xs, idx = np.unique(x, return_index=True)
        f = _CRV_CACHE[key] = _akima(xs, y[idx])
    return f(x_val)


_unfpy_pump.crv_interpolation = crv_akima

# Модель 5: стендовые испытания К. Горидько, 2020-2021 (функция gas_corr в Unifloc VBA, в unfpy ее нет).
# Множитель к напору в зависимости от доли газа (%) и подачи в долях от максимальной (%). Таблица кончается
# на 25% газа и 105% подачи; дальше, как в надстройке, линейное продолжение крайней ячейки.
_GORIDKO_GAS = np.array([0, 1, 2, 3, 5, 7, 9, 12, 15, 18, 21, 25], dtype=float)
_GORIDKO_Q = np.array([0, 11, 21, 32, 37, 42, 53, 63, 65, 72, 74, 77, 81, 84, 86, 89, 92, 95, 100, 105], dtype=float)
_GORIDKO = np.array([
    [1.0, 0.94488189, 0.535433071, 0.322834646, 0.299212598, 0.291338583, 0.267716535, 0.251968504, 0.220472441, 0.196850394, 0.173228346, 0.141732283],
    [1.0, 0.952380952, 0.634920635, 0.428571429, 0.396825397, 0.380952381, 0.357142857, 0.333333333, 0.293650794, 0.261904762, 0.23015873, 0.19047619],
    [1.0, 0.96, 0.736, 0.536, 0.496, 0.472, 0.448, 0.416, 0.368, 0.328, 0.288, 0.24],
    [1.0, 0.97199341, 0.827018122, 0.658978583, 0.601317957, 0.57660626, 0.551894563, 0.510708402, 0.461285008, 0.39538715, 0.345963756, 0.28830313],
    [1.0, 0.979831933, 0.87394958, 0.722689076, 0.655462185, 0.621848739, 0.596638655, 0.554621849, 0.487394958, 0.428571429, 0.369747899, 0.305882353],
    [1.0, 0.982905983, 0.907692308, 0.774358974, 0.700854701, 0.666666667, 0.632478632, 0.581196581, 0.514529915, 0.444444444, 0.384615385, 0.290598291],
    [1.0, 0.98540146, 0.948905109, 0.857664234, 0.775547445, 0.708029197, 0.638686131, 0.565693431, 0.501824818, 0.419708029, 0.328467153, 0.200729927],
    [1.0, 0.983935743, 0.963855422, 0.893574297, 0.799196787, 0.698795181, 0.592369478, 0.512048193, 0.441767068, 0.335341365, 0.200803213, -1.11468e-17],
    [1.0, 0.985324948, 0.964360587, 0.903563941, 0.807127883, 0.693920335, 0.58490566, 0.503144654, 0.419287212, 0.299790356, 0.146750524, -0.1],
    [1.0, 0.983796296, 0.965277778, 0.909722222, 0.805555556, 0.659722222, 0.546296296, 0.428240741, 0.300925926, 0.122685185, -0.162037037, -0.6],
    [1.0, 0.987951807, 0.963855422, 0.910843373, 0.8, 0.648192771, 0.530120482, 0.397590361, 0.240963855, 0.024096386, -0.361445783, -1.1],
    [1.0, 0.986842105, 0.960526316, 0.907894737, 0.784210526, 0.626315789, 0.497368421, 0.342105263, 0.131578947, -0.263157895, -0.789473684, -1.789473684],
    [1.0, 0.984615385, 0.950769231, 0.892307692, 0.753846154, 0.584615385, 0.415384615, 0.215384615, -0.307692308, -1.0, -2.0, -3.0],
    [1.0, 0.98245614, 0.936842105, 0.870175439, 0.698245614, 0.526315789, 0.333333333, -0.070175439, -1.0, -2.0, -3.0, -4.0],
    [1.0, 0.980392157, 0.921568627, 0.843137255, 0.654901961, 0.470588235, 0.254901961, -0.392156863, -2.0, -3.0, -4.0, -5.0],
    [1.0, 0.980392157, 0.892156863, 0.794117647, 0.56372549, 0.367647059, 0.0, -1.5, -5.0, -6.0, -7.0, -8.0],
    [1.0, 0.981818182, 0.848484848, 0.727272727, 0.478787879, 0.181818182, -0.363636364, -3.0, -7.0, -8.0, -9.0, -10.0],
    [1.0, 0.954545455, 0.718181818, 0.536363636, 0.227272727, -0.454545455, -1.818181818, -6.0, -10.0, -11.0, -12.0, -13.0],
    [1.0, 0.9, 0.2, 0.05, -0.5, -2.0, -5.0, -11.0, -15.0, -16.0, -17.0, -18.0],
    [1.0, 0.7, -0.5, -0.7, -1.5, -5.0, -10.0, -17.0, -20.0, -21.0, -22.0, -24.0]
])  # строки: подача, столбцы: доля газа


def _cell(grid: np.ndarray, v: float) -> tuple[int, float]:
    i = int(min(max(np.searchsorted(grid, v, side='left') - 1, 0), len(grid) - 2))
    return i, (v - grid[i]) / (grid[i + 1] - grid[i])


def _goridko(gas_perc: float, q_perc: float) -> float:
    i, t = _cell(_GORIDKO_Q, q_perc)
    j, u = _cell(_GORIDKO_GAS, gas_perc)
    a = _GORIDKO
    return float((1 - t) * (1 - u) * a[i, j] + t * (1 - u) * a[i + 1, j] + (1 - t) * u * a[i, j + 1] + t * u * a[i + 1, j + 1])


def gas_factor(model: int, gas_frac: float, q_rel: float = 1.0) -> float:
    """Множитель к напору ступени из-за свободного газа. Меньше нуля: ступень не качает (срыв подачи)."""
    if model == 5:
        b = gas_frac if 0.0 < gas_frac < 1.0 else 0.0
        return _goridko(b * 100.0, q_rel * 100.0)
    return float(gas_correction_factor(int(model), float(gas_frac)))


@lru_cache(maxsize=256)
def gas_lock_frac(model: int, q_rel: float | None = None) -> float | None:
    """Доля газа, при которой множитель напора обращается в ноль. None: у модели такого предела нет
    (модель 0) или он зависит от подачи, а подача не задана (модель 5)."""
    if model == 0 or (model == 5 and q_rel is None):
        return None
    f = lambda b: gas_factor(model, b, q_rel if q_rel is not None else 1.0)  # noqa: E731
    bs = np.linspace(0.001, 0.999, 500)
    prev = bs[0]
    if f(prev) <= 0:
        return float(prev)
    for b in bs[1:]:
        if f(b) <= 0:
            return float(brentq(f, prev, b))
        prev = b
    return None


def gas_limit_frac(model: int) -> float:
    return GAS_LIMITS.get(model, 0.25)


def repo() -> EquipmentRepository:
    global _REPO
    if _REPO is None:
        _REPO = EquipmentRepository(ESP_DB_PATH)
    return _REPO


def pump_list() -> list:
    """Каталог насосов для интерфейса (только 50 Гц, отсортирован по номинальной подаче)."""
    out = []
    r = repo()
    for pid in r.list_pumps():
        p = r.get_pump(pid)
        if abs(p.freq_hz - 50.0) > 0.1 or len(p.rate_points) < 3:
            continue
        out.append({
            'id': pid,
            'name': p.name,
            'q_nom': p.rate_nom_sm3day,
            'q_opt_min': p.rate_opt_min_sm3day,
            'q_opt_max': p.rate_opt_max_sm3day,
            'q_max': p.rate_max_sm3day,
            'stages_max': p.stages_max,
            'eff_max': p.eff_max,
            'head0': float(p.head_points[0]),
            'd_od_mm': p.d_od_m * 1000.0,
            'd_cas_min_mm': p.d_cas_min_m * 1000.0,
        })
    out.sort(key=lambda x: (x['q_nom'], x['name']))
    return out


def _get_pump_db(c: Case):
    r = repo()
    try:
        return r.get_pump(str(c.pump_id))
    except KeyError:
        return r.get_pump(pump_list()[0]['id'])


class _StandPump(ESPPump):
    """ЭЦН из unfpy с одной поправкой: штраф за газ не зависит от шага интегрирования.

    Когда множитель газовой деградации отрицательный, unfpy вместо напора берет 20 м * множитель НА ШАГ,
    а не на ступень. При счете по одной ступени (так по умолчанию в классе) насос из 400 ступеней отнимает
    тысячи метров, при счете пачками по 14 ступеней всего десятки. Стенд считает пачками ради скорости,
    поэтому отрицательный множитель умножаем на размер пачки: результат получается как при счете по ступеням.
    """

    def _calc_gas_correction(self, gas_frac: float, q_rel: float = 1.0) -> float:
        k = gas_factor(self.gas_correct_model, gas_frac, q_rel)
        return k * max(1, self.dnum_stages_integrate) if k < 0 else k


def _stage_step(stages: int, n_steps: int = 30) -> int:
    """Размер пачки ступеней: около stages / n_steps и по возможности без остатка."""
    lo, hi = max(1, stages // (n_steps + 10)), max(1, stages // (n_steps - 10))
    return min(range(lo, hi + 1), key=lambda d: (stages % d, abs(d - stages / n_steps)))


def _make_pump(c: Case, feed: Feed, fine: bool = False) -> ESPPump:
    pump = _StandPump()
    pump.db = _get_pump_db(c)
    pump.stage_num = int(c.stages)
    pump.freq_hz = float(c.freq)
    pump.fluid = feed
    pump.gas_correct_model = int(c.gas_model)
    pump.gas_correct_stage_by_stage = bool(c.gas_sbs)
    pump.correct_visc = bool(c.visc_corr)
    # интегрируем не по одной ступени, а пачками: на точности почти не сказывается, а считает быстрее
    pump.dnum_stages_integrate = _stage_step(int(c.stages), 90 if fine else 30)
    return pump


def _natsep(c: Case, feed: Feed, q: float, p_int: float, t_int: float, d_cas_mm: float | None = None) -> NaturalSeparation:
    """Геометрия приема и свойства потока для расчета естественной сепарации.

    Зазор считается между колонной и корпусом насоса (диаметр из базы насосов). Калибровки как в CWellSeparation
    из Unifloc VBA: натяжение без поправки (в unfpy по умолчанию множитель 0, и тогда сепарация всегда нулевая).
    """
    db = _get_pump_db(c)
    d_cas = (d_cas_mm if d_cas_mm else c.d_cas) / 1000.0
    ns = NaturalSeparation()
    ns.d_cas_m = d_cas
    ns.d_intake_m = min(db.d_od_m if db.d_od_m > 0 else 0.092, d_cas - 0.005)
    ns.d_tub_m = ns.d_intake_m
    ns.h_intake_m = H_INTAKE
    ns.calibr_st = 1.0
    ns.calibr_li = CALIBR_LI
    f = feed.clone()
    f.q_liq_sm3day = max(q, 1e-6)
    f.fw_fr = c.fw / 100.0
    ns.init_pvt(f, p_int, t_int)
    return ns


def nat_ksep(ns: NaturalSeparation, model: int) -> float:
    """Коэффициент естественной сепарации по выбранной модели, 0..1."""
    try:
        if model == 1:
            k = marquez.ksep_mech(ns)[0]
        else:
            k = float(ns.ksep_simplified_Marquez(ns.qliq_rcm3day, ns.q_gas_rcm3day))
    except Exception:
        k = 0.0
    return max(0.0, min(1.0, k)) if math.isfinite(k) else 0.0


def sigma_vba761(p_atma: float, t_C: float, gamma_oil: float, fw_fr: float) -> float:
    """Поверхностное натяжение жидкость-газ, Н/м, как его отдает CPVT.sigma_liq_Nm в Unifloc VBA 7.61.
    Там calc_ST(p_atma, t_C) вызывается с давлением в МПа (p_calc_MPa), то есть давление занижено в 9,87 раза.
    unfpy подставляет в ту же корреляцию настоящее давление. Стенд считает по unfpy, эта функция нужна для сверки с Excel."""
    arg = p_atma * 0.101325
    api = 141.5 / gamma_oil - 131.5
    t_f = t_C * 1.8 + 32.0
    st68, st100 = 39.0 - 0.2571 * api, 37.5 - 0.2571 * api
    sto = st68 if t_f < 68.0 else (st68 - (min(t_f, 100.0) - 68.0) * (st68 - st100) / 32.0) * math.exp(-0.00086306 * arg / 0.068046)
    stw = 10.0 ** (-(1.19 + 0.01 * arg / 10.0)) * 1000.0
    return (stw * fw_fr + sto * (1.0 - fw_fr)) * 0.001


def _gassep_vba(t: int, g: float, q: float, f: float) -> float:
    """Перенос my_sepfactor из CESPGasSep (Unifloc VBA 7.61): аппроксимация стендовых испытаний внутри измеренной
    области и сшивки снаружи. Полином и границы берутся из unfpy (совпадают с VBA), а сшивки свои: в unfpy две
    угловые области (газа меньше минимума и дебит вне диапазона) считаются не так, как в VBA, см. NOTES_unfpy.md.
    g в %, q в м3/сут, f в об/мин, результат в %."""
    ap = gassep_mod.my_sepfactor_approx
    gmin, gmax = float(gassep_mod.my_gmin(t)), float(gassep_mod.my_gmax(t))
    qmin, qmax = float(gassep_mod.my_qmin(t)), float(gassep_mod.my_qmax(t))
    mult, g100 = 1.3, 100.0

    def low(fn, dfn, mx, x):          # сшивка в области нуля по газу: парабола через 0
        ka = (mx * dfn - fn) / mx / mx
        return ka * x * x + (dfn - 2.0 * mx * ka) * x

    def low_q(fn, dfn, mx, x):        # сшивка в области нуля по дебиту
        return dfn / mx * x * x - dfn * x + fn

    def high(fn, dfn, mx, mx2, x):    # сшивка в области максимума: парабола до нуля в mx2
        r = mx - mx2
        ka = (dfn * r - fn) / r / r
        kb = dfn - 2.0 * ka * mx
        return ka * x * x + kb * x + (-ka * mx2 * mx2 - kb * mx2)

    g_in, q_in = gmin <= g <= gmax, qmin <= q <= qmax
    k = 0.0
    if g_in and q_in:
        k = ap(t, g, q, f)
    elif g_in and q < qmin:                                   # (1)
        k = low_q(ap(t, g, qmin, f), ap(t, g, qmin, f, 'dQ'), qmin, q)
    elif g_in and q > qmax:                                   # (2)
        k = 0.0 if q > mult * qmax else high(ap(t, g, qmax, f), ap(t, g, qmax, f, 'dQ'), qmax, mult * qmax, q)
    elif q_in and g < gmin:                                   # (3)
        k = low(ap(t, gmin, q, f), ap(t, gmin, q, f, 'dG'), gmin, g)
    elif q_in and g > gmax:                                   # (4)
        k = 0.0 if g > g100 else high(ap(t, gmax, q, f), ap(t, gmax, q, f, 'dG'), gmax, g100, g)
    elif g < gmin and q < qmin:                               # (5)
        fn = low_q(ap(t, gmin, qmin, f), ap(t, gmin, qmin, f, 'dQ'), qmin, q)
        k = low(fn, ap(t, gmin, qmin, f, 'dG'), gmin, g)
    elif g < gmin and q > qmax:                               # (6)
        if q > mult * qmax:
            k = 0.0
        else:
            fn = high(ap(t, gmin, qmax, f), ap(t, gmin, qmax, f, 'dQ'), qmax, mult * qmax, q)
            k = low(fn, ap(t, gmin, qmax, f, 'dG'), gmin, g)
    elif g > gmax and q < qmin:                               # (7)
        fn = low_q(ap(t, gmax, qmin, f), ap(t, gmax, qmin, f, 'dQ'), qmin, q)
        k = 0.0 if g > g100 else high(fn, ap(t, gmax, qmin, f, 'dG'), gmax, g100, g)
    else:                                                     # (8)
        if q > mult * qmax or g > g100:
            k = 0.0
        else:
            fn = high(ap(t, gmax, qmax, f), ap(t, gmax, qmax, f, 'dQ'), qmax, mult * qmax, q)
            k = high(fn, ap(t, gmax, qmax, f, 'dG'), gmax, g100, g)
    return max(0.0, min(100.0, float(k)))


def gassep_ksep(sep_type: int, gas_frac: float, q_liq: float, freq: float) -> float:
    """Коэффициент сепарации газосепаратора, 0..1. Аргументы как в CWellSeparation: доля газа на входе в газосепаратор
    (после естественной сепарации), дебит жидкости в стандартных условиях, частота вращения."""
    if sep_type <= 0:
        return 0.0
    try:
        k = _gassep_vba(int(sep_type), gas_frac * 100.0, q_liq, freq * 60.0) / 100.0
    except Exception:
        k = 0.0
    return max(0.0, min(1.0, k)) if math.isfinite(k) else 0.0


def _separation(c: Case, feed: Feed, q: float, p_int: float, t_int: float) -> dict:
    """Естественная сепарация на приеме (Маркес) + газосепаратор, если он установлен."""
    f0 = feed.clone()
    f0.calc(p_int, t_int)
    gas_before = float(f0.gas_fraction_d)
    # коэффициенты считаются по моделям или заданы вручную (режим value_manual в CWellSeparation)
    k_nat = c.k_nat_man / 100.0 if c.k_nat_man >= 0 else nat_ksep(_natsep(c, feed, q, p_int, t_int), c.nat_model)
    k_gs = 0.0
    if c.k_gs_man >= 0:
        k_gs = c.k_gs_man / 100.0
    elif c.gas_sep > 0 and gas_before > 0:
        f1 = feed_mod_after_separation(feed, p_int, t_int, k_nat)
        f1.calc(p_int, t_int)
        k_gs = gassep_ksep(c.gas_sep, float(f1.gas_fraction_d), q, c.freq)
    k_tot = k_nat + (1.0 - k_nat) * k_gs
    f_pump = feed_mod_after_separation(feed, p_int, t_int, k_tot)
    f_pump.calc(p_int, t_int)
    return {
        'feed': f_pump,
        'k_nat': k_nat,
        'k_gs': k_gs,
        'k_tot': k_tot,
        'gas_before': gas_before,
        'gas_pump': float(f_pump.gas_fraction_d),
        'q_mix': float(f_pump.q_mix_rcm3day),
        'q_mix_before': float(f0.q_mix_rcm3day),
        'q_liq_rc': float(f_pump.q_mix_rcm3day) * (1.0 - float(f_pump.gas_fraction_d)),
        'rho_mix': float(f_pump.rho_mix_rc_kgm3),
    }


def esp_chain_up(c: Case, q: float, p_wf: float) -> dict | None:
    """Расчет снизу вверх: забой -> ЭК -> прием -> сепарация -> ЭЦН -> НКТ -> устье.

    Возвращает None, если давления на приеме не хватает (жидкость не доходит до насоса).
    """
    feed = make_feed(c, q)
    hot = c.t_model == 1  # температура считается по теплообмену: снизу вверх вместе с давлением
    tt_cas = tt_tub = h_lev = None
    t_wf = t_inflow(c, q)  # в линейной модели равна пластовой
    if hot:
        p_int, tt_cas = pipe_up_heat(feed, c.h_perf - c.h_pump, c.d_cas, p_wf, t_wf, c.corr, heat_env(c, c.h_pump), h0=c.h_pump)
        t_pump = tt_cas.top
    else:
        t_pump = c.t_at(c.h_pump)
        p_int = pipe_up(feed, c.h_perf - c.h_pump, c.d_cas, p_wf, t_pump, c.t_res, c.corr)
    if p_int <= P_MIN + 0.5:
        return None
    sep = _separation(c, feed, q, p_int, t_pump)
    pump = _make_pump(c, sep['feed'].clone())
    pump.calc_ESP(p_int, t_pump)
    p_dis = float(pump.p_dis_atma)
    q_max = pump.rate_max_sm3day(1)
    gas_k = gas_factor(c.gas_model, sep['gas_pump'], sep['q_mix'] / q_max if q_max > 0 else 1.0)
    # При почти нулевой подаче КПД стремится к нулю и расчетный нагрев в насосе уходит за сотни градусов
    # (теплоотдача в unfpy не учитывается). Ограничиваем нагрев, чтобы не портить расчет НКТ.
    t_dis = min(float(pump.t_dis_C), t_pump + MAX_PUMP_DT)
    f_dis = sep['feed'].clone()
    f_dis.calc(max(p_dis, P_MIN), t_dis)
    q_mix_dis = float(f_dis.q_mix_rcm3day)
    if hot:
        # выше насоса НКТ остывает через затруб: под уровнем в нем жидкость, над уровнем газ (он изолирует лучше)
        h_lev = min(c.h_pump, max(0.0, float(annulus(c, p_int, q, t_pump)['h_dyn'])))
        p_wh, tt_tub = pipe_up_heat(sep['feed'].clone(), c.h_pump, c.d_tub, p_dis, t_dis, c.corr, heat_env(c, c.h_pump, h_lev))
        t_wh = tt_tub.top
    else:
        t_wh = c.t_wh_set + (t_dis - t_pump)
        p_wh = pipe_up(sep['feed'].clone(), c.h_pump, c.d_tub, p_dis, t_wh, t_dis, c.corr)
    return {
        'q': q,
        'p_wf': p_wf,
        'p_int': p_int,
        'p_dis': p_dis,
        't_int': t_pump,
        't_dis': t_dis,
        't_wh': t_wh,
        't_wf': t_wf,
        'p_wh': p_wh, 'p_wh_need': wh_pressure(c, q, sep['feed'], t_wh=t_wh if hot else None),
        '_tt_cas': tt_cas, '_tt_tub': tt_tub, 'h_lev': h_lev,
        'head': float(pump.head_m),
        'power_shaft_kw': float(pump.power_ESP_W) / 1000.0,
        'power_fluid_kw': float(pump.power_fluid_W) / 1000.0,
        'eff': float(pump.eff_ESP_d),
        'q_mix_dis': q_mix_dis,
        'gas_k': gas_k,  # множитель напора первой ступени из-за газа; не больше нуля = срыв подачи
        'sep': {k: v for k, v in sep.items() if k != 'feed'},
        '_feed_pump': sep['feed'],
    }


def vlp_esp_point(c: Case, q: float, known: tuple | None, guess: float | None, tol: float = 0.7) -> dict:
    """Точка кривой лифта с насосом: забойное давление, при котором дебит q доходит до устья с давлением p_wh.

    Считаем ту же цепочку снизу вверх (забой -> ЭК -> прием -> сепарация -> ЭЦН -> НКТ -> устье) и подбираем
    забойное давление методом секущих. known = (p_wf, невязка) уже посчитанной точки, guess = стартовое приближение.
    """
    feed = make_feed(c, q)
    t_pump = c.t_at(c.h_pump)
    # ниже этого забойного давления жидкость до приема насоса не доходит
    p_min = pipe_down(feed, c.h_perf - c.h_pump, c.d_cas, P_MIN + 1.0, t_pump, c.t_res, c.corr) + 0.3
    p_max = 1.6 * c.p_res + 60.0

    def resid(x):
        up = esp_chain_up(c, q, x)
        return -wh_pressure(c, q) - 5.0 if up is None else up['p_wh'] - up['p_wh_need']

    clamp = lambda x: max(p_min, min(p_max, x))  # noqa: E731
    if known is not None and known[0] > p_min:
        xa, ra = known
    else:
        xa = clamp(guess if guess else 0.5 * c.p_res)
        ra = resid(xa)
        guess = None
    if abs(ra) < tol:
        return {'p_wf': xa, 'starved': False}
    xb = clamp(guess if guess else xa - ra)
    if abs(xb - xa) < 0.05:
        xb = clamp(xa - math.copysign(5.0, ra))
    rb = resid(xb)
    for _ in range(5):
        if abs(rb) < tol:
            break
        if xb <= p_min + 1e-6 and rb > 0:
            # насос развивает больше, чем нужно, даже когда на приеме почти пусто
            return {'p_wf': p_min, 'starved': True}
        if abs(rb - ra) < 1e-9:
            xc = clamp(xb - rb)
        else:
            xc = xb - rb * (xb - xa) / (rb - ra)
            if ra * rb < 0:
                lo, hi = min(xa, xb), max(xa, xb)
                if not (lo < xc < hi):
                    xc = 0.5 * (lo + hi)
            xc = clamp(xc)
        rc = resid(xc)
        if ra * rb < 0 and rc * rb > 0:
            xb, rb = xc, rc  # сохраняем вилку: xa остается с другой стороны
        else:
            xa, ra, xb, rb = xb, rb, xc, rc
    if abs(rb) >= tol and ra * rb < 0:
        # невязка меняется скачком (насос «запирается» по газу): решение лежит на самом скачке
        for _ in range(5):
            xm = 0.5 * (xa + xb)
            rm = resid(xm)
            if rm * ra > 0:
                xa, ra = xm, rm
            else:
                xb, rb = xm, rm
        return {'p_wf': 0.5 * (xa + xb), 'starved': False}
    return {'p_wf': xb, 'starved': False}


def pump_passport(c: Case, n: int = 40) -> dict:
    """Паспортная характеристика насоса на воде для текущих числа ступеней и частоты."""
    db = _get_pump_db(c)
    pump = _make_pump(c, Feed())
    k = c.freq / db.freq_hz
    q_max = db.rate_max_sm3day * k
    qs = np.linspace(0.0, q_max, n + 1)
    head = [float(pump.get_head_m(q, c.stages)) for q in qs]
    eff = [float(pump.get_efficiency(q)) for q in qs]
    power = [float(pump.get_power_W(q, c.stages)) / 1000.0 for q in qs]
    pump50 = _make_pump(c, Feed())
    pump50.freq_hz = db.freq_hz
    qs50 = np.linspace(0.0, db.rate_max_sm3day, n + 1)
    head50 = [float(pump50.get_head_m(q, c.stages)) for q in qs50]
    return {
        'name': db.name,
        'q': [float(v) for v in qs],
        'head': head,
        'eff': eff,
        'power_kw': power,
        'q50': [float(v) for v in qs50],
        'head50': head50,
        'q_opt_min': db.rate_opt_min_sm3day * k,
        'q_opt_max': db.rate_opt_max_sm3day * k,
        'q_nom': db.rate_nom_sm3day * k,
        'q_max': q_max,
        'stages_max': db.stages_max,
    }


def _esp_residual(c: Case, q: float, pb: float):
    """Невязка по устьевому давлению: что получилось минус что задано. None = жидкость не доходит."""
    up = esp_chain_up(c, q, ipr_pwf(q, c.p_res, pb, c.pi, c.fw))
    if up is None:
        return None, None
    return up['p_wh'] - up['p_wh_need'], up


def solve_esp(c: Case, pb: float | None = None, n: int = 14) -> dict | None:
    """Рабочая точка скважины с ЭЦН (без построения кривых). Нужна для чувствительности."""
    pb = bubble_point(c) if pb is None else pb
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    qs = rate_grid(q_aof, n)
    fs = []
    for q in qs:
        r, _ = _esp_residual(c, q, pb)
        fs.append(r)

    def f(q):
        r, _ = _esp_residual(c, q, pb)
        return -1e3 if r is None else r

    roots = [(q, s) for q, s in _roots(qs, [(-1e3 if v is None else v) for v in fs], f)]
    stable = [q for q, s in roots if s < 0]
    if not stable:
        return None
    return _settle(c, max(stable), pb)


def _settle(c: Case, q: float, pb: float) -> dict | None:
    """Состояние скважины в найденной рабочей точке.

    Обычно это просто расчет цепочки при дебите q. Но если невязка по устьевому давлению меняется скачком
    (чуть левее насос еще качает, чуть правее по модели unfpy уже запирает поток), точного корня нет:
    режим держится на самой границе, и перепад на насосе равен тому, что требуется для подъема до устья.
    """
    r, up = _esp_residual(c, q, pb)
    if up is None:
        return None
    up['limit'] = None
    if abs(r) <= 2.0:
        return up
    feed = up['_feed_pump']
    if c.t_model == 1:
        p_dis, tt = pipe_down_heat(feed.clone(), c.h_pump, c.d_tub, lambda t: wh_pressure(c, q, feed, t_wh=t), up['t_int'], c.corr,
                                   heat_env(c, c.h_pump, up['h_lev']))
        up.update({'_tt_tub': tt, 't_wh': tt.top, 'p_wh_need': wh_pressure(c, q, feed, t_wh=tt.top)})
    else:
        p_dis = pipe_down(feed.clone(), c.h_pump, c.d_tub, up['p_wh_need'], c.t_wh_set, up['t_int'], c.corr)
        up['t_wh'] = c.t_wh_set
    f_dis = feed.clone()
    f_dis.calc(max(p_dis, P_MIN), up['t_int'])
    up.update({
        'p_dis': p_dis, 't_dis': up['t_int'], 'p_wh': up['p_wh_need'],
        'head': (p_dis - up['p_int']) * ATM / (max(up['sep']['rho_mix'], 1.0) * G),
        'power_shaft_kw': 0.0, 'power_fluid_kw': 0.0, 'eff': 0.0,
        'q_mix_dis': float(f_dis.q_mix_rcm3day),
        'limit': 'gas' if up['gas_k'] < 0.12 else 'jump',
    })
    return up


def annulus_simple(c: Case, p_int: float, p_cas: float | None = None) -> dict:
    """Затруб (оценка): от устья до динамического уровня газ, ниже до приема насоса дегазированная нефть.

    Давление газа растет с глубиной по барометрической формуле (z = 1), столб нефти плотностью rho_oil
    без газа. Уровень находится из условия: давление газа на уровне + вес столба нефти = давление на приеме.
    """
    p_cas = c.p_cas if p_cas is None else p_cas

    def p_gas(h):
        t_avg = 273.15 + 0.5 * (c.t_top + c.t_at(h))
        return p_cas * math.exp(0.03415 * c.gamma_gas * h / t_avg)

    grad = c.rho_oil * G / ATM  # атм/м

    def f(h):
        return p_gas(h) + grad * (c.h_pump - h) - p_int

    if f(0.0) <= 0.0:  # столба нефти до устья не хватает: затруб залит полностью
        p_top = p_int - grad * c.h_pump
        return {'h_dyn': 0.0, 'p_level': p_top, 'state': 'full', 'h': [0.0, c.h_pump], 'p': [p_top, p_int]}
    if f(c.h_pump) >= 0.0:  # газ отжал уровень до приема
        return {'h_dyn': c.h_pump, 'p_level': p_gas(c.h_pump), 'state': 'blown',
                'h': [0.0, c.h_pump], 'p': [p_cas, p_gas(c.h_pump)]}
    h = float(brentq(f, 0.0, c.h_pump, xtol=0.5))
    return {'h_dyn': h, 'p_level': p_gas(h), 'state': 'ok', 'h': [0.0, h, c.h_pump], 'p': [p_cas, p_gas(h), p_int]}


def annulus(c: Case, p_int: float, q: float | None = None, t_int: float | None = None) -> dict:
    """Затруб в рабочей точке по выбранной модели. Без дебита (нечем считать газ в затрубе) всегда простая оценка.

    t_int: температура на приеме, при которой считается сепарация и расход газа в затруб. В расчетной модели температуры
    это температура потока на приеме из расчета теплообмена, а не геотерма на глубине насоса: иначе уровень здесь
    расходился с вкладкой «Затруб», где условия на приеме берутся из рабочей точки (bench_conditions).
    """
    if c.ann_model == 0 or q is None:
        return annulus_simple(c, p_int)
    from stand import annulus as ann_mod  # здесь, а не наверху: модуль сам опирается на engine
    try:
        pt = ann_mod.point(c, q, p_int, c.t_at(c.h_pump) if t_int is None else t_int)
        return ann_mod.level(c, c.ann_model, pt, p_int)
    except Exception:
        return annulus_simple(c, p_int)


def calc_esp(c: Case, n: int = 15, with_profile: bool = True) -> dict:
    pb = bubble_point(c)
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    qs = rate_grid(q_aof, n)
    ipr = [ipr_pwf(q, c.p_res, pb, c.pi, c.fw) for q in qs]
    vlp_nat = [vlp_natural(c, q) for q in qs]

    keys = ('dp_pump', 'dp_req', 'p_int', 'gas_pump', 'gas_before', 'q_mix', 'q_mix_before', 'q_liq_rc', 'q_mix_avg')
    cur = {k: [] for k in keys}
    ups, vlp_esp, resid = [], [], []

    def node(up):
        """Значения кривых в одной точке. Узел на насосе: приток приносит на прием p_int, насос меняет
        давление на dp_pump (может и отнимать), а чтобы дойти до устья, на выкиде нужно p_dis_need."""
        t_d = up['t_dis']
        t_top = up['_tt_tub'] if c.t_model == 1 else c.t_wh_set + (t_d - up['t_int'])
        p_dis_need = pipe_down(up['_feed_pump'].clone(), c.h_pump, c.d_tub, up['p_wh_need'], t_top, t_d, c.corr)
        sep = up['sep']
        return {'dp_pump': up['p_dis'] - up['p_int'], 'dp_req': p_dis_need - up['p_int'], 'p_int': up['p_int'],
                'gas_pump': sep['gas_pump'], 'gas_before': sep['gas_before'], 'q_mix': sep['q_mix'],
                'q_mix_before': sep['q_mix_before'], 'q_liq_rc': sep['q_liq_rc'],
                'q_mix_avg': 0.5 * (sep['q_mix'] + up['q_mix_dis'])}

    for q, pwf in zip(qs, ipr):
        up = esp_chain_up(c, q, pwf)
        ups.append(up)
        if up is None:
            for k in keys:
                cur[k].append(None)
            resid.append(-1e3)
            continue
        resid.append(up['p_wh'] - up['p_wh_need'])
        v = node(up)
        for k in keys:
            cur[k].append(v[k])

    # кривая лифта с насосом; стартуем от решения в соседней точке
    guess = None
    for q, pwf, up in zip(qs, ipr, ups):
        known = (pwf, up['p_wh'] - up['p_wh_need']) if up is not None else None
        pt = vlp_esp_point(c, q, known, guess)
        vlp_esp.append(pt['p_wf'])
        guess = pt['p_wf']

    def f(q):
        r, _ = _esp_residual(c, q, pb)
        return -1e3 if r is None else r

    points = []
    for q, sgn in _roots(qs, resid, f):
        points.append({'q': q, 'p_wf': ipr_pwf(q, c.p_res, pb, c.pi, c.fw), 'stable': sgn < 0})
    stable = sorted((p for p in points if p['stable']), key=lambda p: -p['q'])
    op_pt, up = None, None
    for p in stable:
        up = _settle(c, p['q'], pb)
        if up is not None:
            op_pt = p
            break

    # с какого дебита газа в насосе больше предела: уточняем делением пополам между точками сетки
    gas_lock = None
    known = [(float(q), u['gas_k'] <= 0) for q, u in zip(qs, ups) if u is not None]
    for (qa, la), (qb_, lb) in zip(known, known[1:]):
        if not la and lb:
            for _ in range(6):
                qm = 0.5 * (qa + qb_)
                um = esp_chain_up(c, qm, ipr_pwf(qm, c.p_res, pb, c.pi, c.fw))
                if um is None or um['gas_k'] <= 0:
                    qb_ = qm
                else:
                    qa = qm
            gas_lock = {'q_from': 0.5 * (qa + qb_)}
            break
    if gas_lock is None and known and known[0][1]:
        gas_lock = {'q_from': known[0][0]}
    if gas_lock:
        gas_lock['limit'] = gas_lock_frac(c.gas_model)  # None: предел зависит от подачи (модель 5)
        if op_pt and up.get('limit') == 'gas':
            gas_lock['q_from'] = op_pt['q']

    passport = pump_passport(c)
    curves = {'q': [float(v) for v in qs], 'ipr': [float(v) for v in ipr], 'vlp_nat': [float(v) for v in vlp_nat],
              'vlp': vlp_esp, 'ipr_full': _ipr_curve(c, pb, q_aof)}
    curves.update(cur)
    res = {
        'mode': 'esp',
        'case': c.to_dict(),
        'pb': pb,
        'q_aof': q_aof,
        'curves': curves,
        'passport': passport,
        'ipr_knee': ipr_knee(c, pb),
        'gas_lock': gas_lock,
        'gas_limit': gas_limit_frac(c.gas_model),
        'pwf_window': None,
        'gas_model': GAS_MODELS[c.gas_model],
        'points': points,
        'op': None,
        'profile': None,
        'messages': [],
        'all_resid_positive': all(r > 0 for r in resid),
        'starved_all': all(u is None for u in ups),
    }
    if op_pt:
        q = op_pt['q']
        op_pt['limit'] = up['limit']
        fw = c.fw / 100.0
        ann = annulus(c, up['p_int'], q, up['t_int'])
        power_el = up['power_shaft_kw'] / MOTOR_EFF
        q_oil = q * (1 - fw)
        sep = up['sep']
        res['op'] = {
            'q_liq': q,
            'q_oil': q_oil,
            'q_wat': q * fw,
            'q_gas': q_oil * c.rp_eff,
            'p_wf': up['p_wf'],
            'drawdown': c.p_res - up['p_wf'],
            'q_rel': q / q_aof if q_aof > 0 else 0.0,
            'p_int': up['p_int'],
            'p_dis': up['p_dis'],
            'dp_pump': up['p_dis'] - up['p_int'],
            'head': up['head'],
            't_dis': up['t_dis'],
            't_int': up['t_int'],
            't_wh': up['t_wh'],
            't_wf': up['t_wf'],
            'q_mix': sep['q_mix'],
            'q_mix_before': sep['q_mix_before'],
            'q_liq_rc': sep['q_liq_rc'],
            'q_gas_rc': sep['q_mix'] - sep['q_liq_rc'],
            'q_mix_dis': up['q_mix_dis'],
            'q_mix_avg': 0.5 * (sep['q_mix'] + up['q_mix_dis']),
            'gas_before': sep['gas_before'],
            'gas_pump': sep['gas_pump'],
            'k_nat': sep['k_nat'],
            'k_gs': sep['k_gs'],
            'k_tot': sep['k_tot'],
            'eff': up['eff'],
            'power_shaft_kw': up['power_shaft_kw'],
            'power_fluid_kw': up['power_fluid_kw'],
            'power_el_kw': power_el,
            'energy_kwh_m3': power_el * 24.0 / q if q > 0 else None,
            'energy_kwh_t_oil': power_el * 24.0 / (q_oil * c.gamma_oil) if q_oil > 0.01 else None,
            'h_dyn': ann['h_dyn'],
            'submergence': c.h_pump - ann['h_dyn'],
            'p_cas': c.p_cas,
            'p_cas_eff': ann.get('p_cas', c.p_cas),
            'p_cas_limit': ann.get('p_limit'),
            'ann_model': c.ann_model,
            'p_level': ann['p_level'],
            'annulus': ann['state'],
            'limit': up['limit'],
            'gas_k': up['gas_k'],
            'zone': _zone(0.5 * (sep['q_mix'] + up['q_mix_dis']), passport),
        }
        # добавляем рабочую точку в кривые, чтобы линии на графиках проходили точно через нее
        i = int(np.searchsorted(curves['q'], q))
        dp = up['p_dis'] - up['p_int']
        for key, val in (('q', q), ('ipr', up['p_wf']), ('vlp_nat', vlp_natural(c, q)), ('vlp', up['p_wf']),
                         ('dp_pump', dp), ('dp_req', dp), ('p_int', up['p_int']),
                         ('gas_pump', sep['gas_pump']), ('gas_before', sep['gas_before']), ('q_mix', sep['q_mix']),
                         ('q_mix_before', sep['q_mix_before']), ('q_liq_rc', sep['q_liq_rc']),
                         ('q_mix_avg', 0.5 * (sep['q_mix'] + up['q_mix_dis']))):
            curves[key].insert(i, float(val))
        if with_profile:
            res['profile'] = _esp_profile(c, q, up)
            res['profile']['annulus'] = {'h': ann['h'], 'p': ann['p']}
    # хвост кривых между последней рассчитанной точкой сетки и потенциалом пласта: там расход смеси растет быстрее всего,
    # а сетка дебитов кончается. Нужен графику «от забойного давления» и нижней границе окна применимости насоса
    tail = {k: [] for k in ('q', 'ipr', 'q_mix', 'q_mix_before', 'q_liq_rc', 'q_mix_avg', 'gas_pump')}
    q_last = max((float(q) for q, u in zip(qs, ups) if u is not None), default=None)
    if q_last is not None and q_last < q_aof:
        for x in (0.2, 0.4, 0.6, 0.8):
            qm = q_last + (q_aof - q_last) * x
            pm = ipr_pwf(qm, c.p_res, pb, c.pi, c.fw)
            um = esp_chain_up(c, qm, pm)
            if um is None:
                break
            sp = um['sep']
            for k, v in (('q', qm), ('ipr', pm), ('q_mix', sp['q_mix']), ('q_mix_before', sp['q_mix_before']), ('q_liq_rc', sp['q_liq_rc']),
                         ('q_mix_avg', 0.5 * (sp['q_mix'] + um['q_mix_dis'])), ('gas_pump', sp['gas_pump'])):
                tail[k].append(float(v))
    res['tail'] = tail
    res['pwf_window'] = pwf_window(curves, passport, res['gas_limit'], tail)   # после вставки рабочей точки в кривые
    res['messages'] = _messages_esp(c, res)
    return res


def pwf_window(curves: dict, passport: dict, gas_limit: float, tail: dict = None):
    """Окно забойных давлений, в котором насос применим на этой глубине спуска: средний расход смеси в насосе
    (прием и выкид пополам, тот же критерий, что в _zone) лежит в рабочей зоне, а доля газа на входе в насос
    не выше предела. Кривые берутся из расчета по сетке дебитов, между точками линейная интерполяция.
    tail: точки ниже последней точки сетки (см. calc_esp), чтобы нижняя граница не обрывалась на сетке.
    Возвращает границы окна, дебиты жидкости на них и причину каждой границы, либо None, если окна нет."""
    pts = [(p, q, qa, g) for src in (curves, tail or {'q': []})
           for p, q, qa, g in zip(src['ipr'] if src['q'] else [], src['q'], src.get('q_mix_avg', []), src.get('gas_pump', []))
           if qa is not None and g is not None]
    if len(pts) < 2:
        return None
    pts.sort(key=lambda v: v[0])
    p, q, qa, g = (np.array(v, dtype=float) for v in zip(*pts))
    pp = np.linspace(p[0], p[-1], 801)
    qa_f, g_f, q_f = np.interp(pp, p, qa), np.interp(pp, p, g), np.interp(pp, p, q)
    ok = (qa_f >= passport['q_opt_min']) & (qa_f <= passport['q_opt_max']) & (g_f <= gas_limit)
    best, i = None, 0
    while i < len(pp):   # самый длинный непрерывный участок
        if ok[i]:
            j = i
            while j + 1 < len(pp) and ok[j + 1]:
                j += 1
            if best is None or j - i > best[1] - best[0]:
                best = (i, j)
            i = j + 1
        else:
            i += 1
    if best is None or best[1] == best[0]:
        return None
    i, j = best

    def why(k, edge):
        if k == edge:
            return 'end'   # край рассчитанной кривой: дальше стенд не считал
        if g_f[k] > gas_limit:
            return 'gas'
        return 'left' if qa_f[k] < passport['q_opt_min'] else 'right'

    return {'p_lo': float(pp[i]), 'p_hi': float(pp[j]), 'q_lo': float(q_f[i]), 'q_hi': float(q_f[j]),
            'lo_by': why(max(i - 1, 0), i), 'hi_by': why(min(j + 1, len(pp) - 1), j)}


def _zone(q_mix: float, passport: dict) -> str:
    if q_mix < passport['q_opt_min']:
        return 'left'
    if q_mix > passport['q_opt_max']:
        return 'right'
    return 'ok'


def _esp_profile(c: Case, q: float, up: dict) -> dict:
    """Профиль давления по стволу в рабочей точке: НКТ над насосом, скачок на насосе, ЭК под насосом."""
    t_pump, t_dis = up['t_int'], up['t_dis']
    hot = c.t_model == 1
    tub = pipe_profile(up['_feed_pump'].clone(), c.h_pump, c.d_tub, up['p_wh'], up['_tt_tub'] if hot else c.t_wh_set + (t_dis - t_pump), t_dis,
                       c.corr, n=31, with_map=True)
    cas = pipe_profile(make_feed(c, q), c.h_perf - c.h_pump, c.d_cas, up['p_int'], up['_tt_cas'] if hot else t_pump, c.t_res, c.corr, n=11)
    prof = {'h': list(tub['l']) + [c.h_pump + v for v in cas['l']]}
    for k in tub:
        if k not in ('l', 'map', 'flow'):
            prof[k] = list(tub[k]) + list(cas[k])
    prof['flow'] = tub['flow'] + [[k, a + c.h_pump, b + c.h_pump] for k, a, b in cas['flow']]
    prof['map'] = tub['map']
    prof.update({'h_pump': c.h_pump, 'p_int': up['p_int'], 'p_dis': up['p_dis'], 'n_tub': len(tub['l'])})
    _profile_extras(c, prof)
    return prof


def _messages_esp(c: Case, res: dict) -> list:
    m = []
    op = res['op']
    pb = res['pb']
    db = _get_pump_db(c)
    if c.stages > db.stages_max > 0:
        m.append({'level': 'warn', 'text': f'У насоса {db.name} по каталогу максимум {db.stages_max} ступеней, задано {c.stages}.'})
    if db.d_cas_min_m > 0 and c.d_cas < db.d_cas_min_m * 1000.0:
        m.append({'level': 'bad', 'text': f'Насос {db.name} не проходит в колонну: нужен внутренний диаметр от {db.d_cas_min_m * 1000:.0f} мм, '
                                           f'а задано {c.d_cas:.0f} мм.'})
    if op is None:
        if res['starved_all'] or not res['all_resid_positive']:
            m.append({'level': 'bad', 'text': 'Рабочей точки нет: насос не может поднять жидкость до устья ни при каком дебите. '
                                               'Добавьте ступеней, поднимите частоту или возьмите другой типоразмер.'})
        else:
            m.append({'level': 'bad', 'text': 'Насос развивает больше, чем может дать пласт: на всем диапазоне притока давление на устье выше заданного. '
                                               'В жизни это срыв подачи: насос откачает уровень до приема. Уменьшите частоту или число ступеней.'})
        return m
    dp = op['dp_pump']
    if op['limit'] or (dp < 0 and op['gas_k'] < 0.18):
        act = f'отнимает {-dp:.0f} атм' if dp < 0 else f'добавляет всего {dp:.0f} атм'
        lock = gas_lock_frac(c.gas_model)
        lim_txt = f' при пределе {lock * 100:.0f}%' if lock else ''
        m.append({'level': 'bad', 'text': f'Режим держится на границе срыва подачи: газа в насосе {op["gas_pump"] * 100:.0f}%{lim_txt}'
                                           f', насос {act}. Чуть правее по модели unfpy насос запирает поток полностью. '
                                           'В жизни это пульсации подачи и остановки по недогрузу.'})
    elif dp < 0:
        m.append({'level': 'bad', 'text': f'Насос работает как сопротивление: отнимает {-dp:.0f} атм. Через него идет {op["q_mix_avg"]:.0f} м³/сут смеси, '
                                           f'а максимальная подача этого типоразмера {res["passport"]["q_max"]:.0f}. Скважина идет через насос сама.'})
    if c.k_nat_man >= 0 or c.k_gs_man >= 0:
        what = ' и '.join(t for t, on in (('естественной сепарации', c.k_nat_man >= 0), ('газосепаратора', c.k_gs_man >= 0)) if on)
        m.append({'level': 'info', 'text': f'Коэффициент {what} задан вручную (вкладка «Сепарация»): в затруб уходит {op["k_tot"] * 100:.0f}% свободного газа '
                                            'при любом дебите.'})
    if op['annulus'] == 'blown' and c.ann_model == 0:
        m.append({'level': 'warn', 'text': f'Затрубное давление {c.p_cas:.0f} атм не меньше давления на приеме {op["p_int"]:.0f} атм: '
                                            'по оценке уровень отжат до приема, газ из затруба идет в насос.'})
    elif op['annulus'] == 'blown':
        m.append({'level': 'warn', 'text': f'Затрубное давление {c.p_cas:.0f} атм выше предельного {op["p_cas_limit"]:.0f} атм '
                                            f'(затруб целиком в газе при {op["p_int"]:.0f} атм на приеме): уровень отжат до приема, газ из затруба идет в насос.'})
    elif op['annulus'] == 'full' and c.ann_model == 0:
        m.append({'level': 'info', 'text': 'По оценке затруб залит жидкостью до устья: давления на приеме хватает, чтобы поднять столб нефти выше устья.'})
    elif op['annulus'] == 'full':
        m.append({'level': 'info', 'text': f'Столб нефти с газом по расчету доходит до устья с давлением {op["p_cas_eff"]:.0f} атм, это выше заданных '
                                            f'{c.p_cas:.0f} атм: затруб залит, уровня нет. Подробности на вкладке «Затруб».'})
    if op['zone'] == 'left':
        m.append({'level': 'warn', 'text': f'Насос работает левее рабочей зоны: через него идет в среднем {op["q_mix_avg"]:.0f} м³/сут, '
                                            f'а зона начинается с {res["passport"]["q_opt_min"]:.0f}. Низкий КПД, перегрев, осевая нагрузка вниз. Типоразмер великоват.'})
    elif op['zone'] == 'right':
        m.append({'level': 'warn', 'text': f'Насос работает правее рабочей зоны: через него идет в среднем {op["q_mix_avg"]:.0f} м³/сут, '
                                            f'а зона заканчивается на {res["passport"]["q_opt_max"]:.0f}. Всплытие рабочих колес, ускоренный износ. Типоразмер маловат.'})
    elif dp >= 0:
        m.append({'level': 'ok', 'text': f'Насос в рабочей зоне: через него идет {op["q_mix"]:.0f} м³/сут на входе и {op["q_mix_dis"]:.0f} на выходе '
                                          f'(на поверхности это {op["q_liq"]:.0f} м³/сут жидкости). Объем сжимается, потому что газ растворяется.'})
    if op['gas_pump'] > gas_limit_frac(c.gas_model):
        m.append({'level': 'bad', 'text': f'Свободного газа на приеме {op["gas_pump"] * 100:.0f}% (после сепарации). Это выше допустимых '
                                           f'{gas_limit_frac(c.gas_model) * 100:.0f}% для этого типа насоса: напор деградирует, возможен срыв подачи. Опустите насос глубже или поставьте газосепаратор.'})
    elif op['gas_pump'] > 0.10:
        m.append({'level': 'warn', 'text': f'Свободного газа на приеме {op["gas_pump"] * 100:.0f}%: первые ступени работают с пониженным напором.'})
    if op['submergence'] < 100 and op['annulus'] == 'ok':
        m.append({'level': 'warn', 'text': f'Погружение под динамический уровень всего {op["submergence"]:.0f} м (оценка). Запаса почти нет.'})
    if op['p_wf'] < 0.5 * pb:
        m.append({'level': 'info', 'text': f'Забойное давление {op["p_wf"]:.0f} атм, это меньше половины давления насыщения ({pb:.0f} атм). '
                                            'Много газа в призабойной зоне, на практике так обычно не работают.'})
    return m + _knee_message(res)


# --------------------------------------------------------------------------------------
# Быстрая рабочая точка, чувствительность, семейства кривых
# --------------------------------------------------------------------------------------
def solve_natural(c: Case, pb: float | None = None, n: int = 14) -> dict | None:
    """Рабочая точка фонтанной скважины без построения кривых."""
    pb = bubble_point(c) if pb is None else pb
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    qs = rate_grid(q_aof, n)

    def f(q):
        return vlp_natural(c, q) - ipr_pwf(q, c.p_res, pb, c.pi, c.fw)

    roots = _roots(qs, [f(q) for q in qs], f)
    stable = [q for q, s in roots if s > 0]
    if not stable:
        return None
    q = max(stable)
    return {'q': q, 'p_wf': ipr_pwf(q, c.p_res, pb, c.pi, c.fw), 't_wh': nat_heat(c, q)['t_wh'] if c.t_model == 1 else c.t_wh_set,
            't_wf': t_inflow(c, q, pb)}


def solve(c: Case) -> dict:
    """Рабочая точка для текущего способа эксплуатации: дебиты и забойное давление (нули, если точки нет)."""
    r = solve_esp(c) if c.lift == 'esp' else solve_natural(c)
    fw = c.fw / 100.0
    if r is None:
        return {'ok': False, 'q_liq': 0.0, 'q_oil': 0.0, 'p_wf': None, 'p_int': None, 'gas_pump': None}
    out = {'ok': True, 'q_liq': r['q'], 'q_oil': r['q'] * (1 - fw), 'p_wf': r['p_wf'], 'p_int': None, 'gas_pump': None}
    if c.lift == 'esp':
        out['p_int'] = r['p_int']
        out['gas_pump'] = r['sep']['gas_pump']
    return out


# Параметры, которые можно «шевелить». kind: rel = относительное изменение, abs = абсолютное.
# --------------------------------------------------------------------------------------
# Стенд насоса: ЭЦН отдельно от скважины (вкладка «Анализ ЭЦН»)
# --------------------------------------------------------------------------------------
BENCH_P_DEFAULT = 60.0  # давление на приеме, если скважина с этим насосом не работает и взять его неоткуда
RHO_WATER = 1000.0  # вода для паспортной характеристики, кг/м3


def pump_trace(pump: ESPPump, p_int: float, t_int: float, record: bool = False) -> dict:
    """Расчет насоса от приема к выкиду с записью состояния по ступеням.

    Повторяет ESPPump.calc_ESP из unfpy шаг в шаг (совпадение проверяется в tests/check.py), но запоминает
    давление, температуру, долю газа и напор ступени вдоль насоса: в unfpy эти кривые наружу не выдаются.
    """
    fl = pump.fluid
    dn = max(1, pump.dnum_stages_integrate)
    model = pump.gas_correct_model
    pump._corrections_clear()
    p_st, t_st = float(p_int), float(t_int)
    fl.calc(p_st, t_st)
    gas_int, q_mix_int = float(fl.gas_fraction_d), float(fl.q_mix_rcm3day)
    rho_int = float(fl.rho_mix_rc_kgm3)
    nu_int = float(fl.mu_mix_cP) / (rho_int / 1000.0) if rho_int > 0 else 1.0
    max_q = pump.rate_max_sm3day(1)
    q_rel_int = q_mix_int / max_q if max_q > 0 else 1.0
    gas_corr = pump._calc_gas_correction(gas_int, q_rel_int)
    k_int = gas_factor(model, gas_int, q_rel_int)
    k_min = k_int
    nodes = {'stage': [0.0], 'p': [p_st], 't': [t_st], 'gas': [gas_int], 'q_mix': [q_mix_int]}
    mids = {'stage': [], 'head': [], 'k': []}
    head = pow_fluid = pow_esp = 0.0
    dp_avg = dt_avg = 0.0
    n = 0
    while n < pump.stage_num:
        nst = dn if (pump.stage_num - n) >= dn else 1
        if p_st + dp_avg < 1:
            p_st = 0.9
            break
        fl.calc(p_st + dp_avg, t_st + dt_avg)
        q_mix = fl.q_mix_rcm3day
        if pump.gas_correct_stage_by_stage:
            max_q = pump.rate_max_sm3day(1)
            q_rel = q_mix / max_q if max_q > 0 else 1.0
            gas_corr = pump._calc_gas_correction(fl.gas_fraction_d, q_rel)
            k_min = min(k_min, gas_factor(model, float(fl.gas_fraction_d), q_rel))
        q_degr = q_mix / max(pump.calibr_rate, 0.01)
        rho = fl.rho_mix_rc_kgm3
        nu = fl.mu_mix_cP / (rho / 1000.0) if rho > 0 else 1.0
        h = pump.get_head_m(q_degr, nst, nu) * pump.calibr_head
        h = h * gas_corr if gas_corr > 0 else 20 * gas_corr
        head += h
        dp = _unfpy_pump.head_dP_atma(rho, h)
        p_st += dp
        dp_avg = dp / 2
        if dp > 0:
            pf = q_mix / _unfpy_pump.CONVERT_DAY_SEC * dp * _unfpy_pump.CONVERT_ATMA_PA
            pe = pump.get_power_W(q_degr, nst, nu) * rho / 1000 * pump.calibr_power
            pow_fluid += pf
            pow_esp += pe
            dt = _unfpy_pump.stage_dT_C(_unfpy_pump.G, h, fl.cmix_JkgC(), pf / pe if pe > 0 else 0)
            t_st = min(t_st + dt, 299)
            dt_avg = dt / 2
        if record:
            mids['stage'].append(n + nst / 2)
            mids['head'].append(float(h) / nst)
            mids['k'].append(float(gas_corr / dn if gas_corr < 0 else gas_corr))
        n += nst
        if record:
            fl.calc(max(p_st, 0.9), t_st)
            nodes['stage'].append(float(n))
            nodes['p'].append(float(max(p_st, 0.9)))
            nodes['t'].append(float(t_st))
            nodes['gas'].append(float(fl.gas_fraction_d))
            nodes['q_mix'].append(float(fl.q_mix_rcm3day))
    out = {
        'p_int': float(p_int), 't_int': float(t_int), 'p_dis': float(p_st), 't_dis': float(t_st),
        'dp': float(p_st - p_int), 'head': float(head), 'power_fluid_kw': pow_fluid / 1000.0, 'power_kw': pow_esp / 1000.0,
        'eff': pow_fluid / pow_esp if pow_esp > 0 else 0.0,
        'gas_int': gas_int, 'q_mix_int': q_mix_int, 'q_rel': q_rel_int, 'nu_int': nu_int, 'rho_int': rho_int,
        'k_int': float(k_int), 'k_min': float(k_min), 'stages_done': int(n),
        # срыв подачи: первая ступень не качает или давление внутри насоса упало до нуля раньше последней ступени
        'locked': bool(k_int <= 0 or n < pump.stage_num or p_st <= 1.0),
    }
    if record:
        out['nodes'], out['mids'] = nodes, mids
    return out


def _bench_sep(c: Case, feed: Feed, q: float, p_int: float, t_int: float) -> dict:
    """Что попадает в насос: расчетная сепарация (как в скважине) или заданная доля газа в затруб."""
    if c.b_sep < 0:
        return _separation(c, feed, q, p_int, t_int)
    k = c.b_sep / 100.0
    f0 = feed.clone()
    f0.calc(p_int, t_int)
    fp = feed_mod_after_separation(feed, p_int, t_int, k)
    fp.calc(p_int, t_int)
    return {
        'feed': fp, 'k_nat': None, 'k_gs': None, 'k_tot': k,
        'gas_before': float(f0.gas_fraction_d), 'gas_pump': float(fp.gas_fraction_d),
        'q_mix': float(fp.q_mix_rcm3day), 'q_mix_before': float(f0.q_mix_rcm3day),
        'q_liq_rc': float(fp.q_mix_rcm3day) * (1.0 - float(fp.gas_fraction_d)), 'rho_mix': float(fp.rho_mix_rc_kgm3),
    }


def bench_point(c: Case, q: float, p_int: float, t_int: float, model: int | None = None, record: bool = False) -> dict:
    """Насос на стенде: дебит жидкости q (на поверхности) при заданных давлении и температуре на приеме."""
    feed = make_feed(c, q)
    sep = _bench_sep(c, feed, q, p_int, t_int)
    pump = _make_pump(c, sep['feed'].clone())
    if model is not None:
        pump.gas_correct_model = model
    tr = pump_trace(pump, p_int, t_int, record)
    f_dis = sep['feed'].clone()
    f_dis.calc(max(tr['p_dis'], P_MIN), min(tr['t_dis'], t_int + MAX_PUMP_DT))
    tr.update({'q': float(q), 'q_mix_dis': float(f_dis.q_mix_rcm3day), 'gas_dis': float(f_dis.gas_fraction_d),
               'gas_before': sep['gas_before'], 'q_mix_before': sep['q_mix_before'],
               'k_nat': sep['k_nat'], 'k_gs': sep['k_gs'], 'k_tot': sep['k_tot']})
    return tr


def bench_conditions(c: Case) -> dict:
    """Условия на приеме: заданные или взятые из рабочей точки скважины с этим насосом."""
    well = None
    if c.b_pint <= 0 or c.b_q <= 0:
        try:
            well = solve_esp(c)
        except Exception:
            well = None
    t_int = c.b_tint if c.b_tint > 0 else (well['t_int'] if (well and c.t_model == 1) else c.t_at(c.h_pump))
    p_int = c.b_pint if c.b_pint > 0 else (well['p_int'] if well else BENCH_P_DEFAULT)
    db = _get_pump_db(c)
    if c.b_q > 0:
        q = c.b_q
    elif well:
        q = well['q']
    else:  # скважина не работает: берем дебит, при котором через насос идет номинальная подача
        q_nom = db.rate_nom_sm3day * c.freq / db.freq_hz
        ref = bench_point(c, q_nom, p_int, t_int)
        q = q_nom * q_nom / max(ref['q_mix_int'], 1e-6)
    return {
        'p_int': float(p_int), 't_int': float(t_int), 'q': float(q),
        'p_int_user': c.b_pint > 0, 't_int_user': c.b_tint > 0, 'q_user': c.b_q > 0, 'sep_user': c.b_sep >= 0,
        'from_well': well is not None,
        # рабочая точка скважины лежит на кривых стенда, только если условия на приеме те же, что в скважине
        'well': None if well is None else {'q': well['q'], 'p_int': well['p_int'], 'p_dis': well['p_dis'],
                                            'dp': well['p_dis'] - well['p_int'], 't_dis': well['t_dis'], 'limit': well['limit']},
        'linked': well is not None and c.b_pint <= 0 and c.b_tint <= 0 and c.b_sep < 0,
    }


def calc_bench(c: Case, n: int = 26) -> dict:
    """Вкладка «Анализ ЭЦН»: характеристики насоса на смеси при заданных условиях на приеме."""
    cond = bench_conditions(c)
    p_int, t_int, q0 = cond['p_int'], cond['t_int'], cond['q']
    db = _get_pump_db(c)
    kf = c.freq / db.freq_hz
    q_max_pump = db.rate_max_sm3day * kf
    passport = pump_passport(c)

    op = bench_point(c, q0, p_int, t_int, record=True)
    cond['k_sep'] = op['k_tot'] * 100.0
    ratio = max(op['q_mix_int'] / q0, 0.05)  # сколько смеси на приеме приходится на кубометр жидкости на поверхности
    q_top = max(1.12 * q_max_pump / ratio, q0 * 1.15)
    qs = sorted(set(np.linspace(q_top * 0.03, q_top, n).tolist() + [q0]))
    pts = [bench_point(c, q, p_int, t_int) for q in qs]
    keys = ('dp', 'p_dis', 't_dis', 'head', 'eff', 'power_kw', 'gas_int', 'gas_before', 'q_mix_int', 'q_mix_dis', 'k_int', 'k_min', 'k_tot', 'locked')
    mix = {k: [pt[k] for pt in pts] for k in keys}
    nogas = None
    if c.gas_model != 0:
        pn = [bench_point(c, q, p_int, t_int, model=0) for q in qs]
        nogas = {'dp': [pt['dp'] for pt in pn], 'eff': [pt['eff'] for pt in pn]}
        op_nogas = bench_point(c, q0, p_int, t_int, model=0)
    else:
        op_nogas = op
    wq = passport['q']
    water = {'q': wq, 'dp': [RHO_WATER * G * h / ATM for h in passport['head']], 'eff': passport['eff'], 'power_kw': passport['power_kw']}

    # границы рабочей зоны в дебитах жидкости на поверхности: зона паспорта задана по подаче смеси на приеме
    qm = np.array(mix['q_mix_int'])
    inc = bool(np.all(np.diff(qm) > 0))
    to_liq = lambda v: float(np.interp(v, qm, qs)) if inc and qm[0] <= v <= qm[-1] else None  # noqa: E731
    zone = {'q_min': to_liq(passport['q_opt_min']), 'q_max': to_liq(passport['q_opt_max']),
            'q_nom': to_liq(passport['q_nom']), 'q_end': to_liq(q_max_pump)}

    # деградация напора по газу: все модели на одном графике
    bs = np.linspace(0.0, 0.9, 91)
    degr = []
    for m in (1, 2, 3, 4, 5):
        b_m = bs[bs <= 0.25 + 1e-9] if m == 5 else bs  # таблица стенда Горидько кончается на 25% газа
        degr.append({'model': m, 'name': GAS_MODELS[m], 'gas': [float(b) for b in b_m],
                     'k': [max(gas_factor(m, float(b), op['q_rel']), -1.0) for b in b_m], 'limit': GAS_LIMITS[m],
                     'lock': gas_lock_frac(m, round(op['q_rel'], 3) if m == 5 else None)})

    op.update({
        'dp_nogas': op_nogas['dp'], 'dp_water': RHO_WATER * G * float(np.interp(op['q_mix_int'], wq, passport['head'])) / ATM
        if op['q_mix_int'] <= wq[-1] else None,
        'zone': _zone(0.5 * (op['q_mix_int'] + op['q_mix_dis']), passport),
        'q_mix_avg': 0.5 * (op['q_mix_int'] + op['q_mix_dis']),
        'heat': op['t_dis'] - t_int, 'hot': op['t_dis'] - t_int > MAX_PUMP_DT,
        'power_el_kw': op['power_kw'] / MOTOR_EFF,
        'head_stage': op['head'] / max(int(c.stages), 1),
    })
    res = {
        'mode': 'bench', 'case': c.to_dict(), 'cond': cond, 'op': op, 'q': [float(v) for v in qs], 'q_top': float(q_top),
        'mix': mix, 'nogas': nogas, 'water': water, 'zone': zone, 'degr': degr, 'passport': passport,
        'gas_limit': gas_limit_frac(c.gas_model), 'gas_lock': gas_lock_frac(c.gas_model, round(op['q_rel'], 3) if c.gas_model == 5 else None),
        'gas_model': GAS_MODELS[c.gas_model], 't_cap': t_int + MAX_PUMP_DT, 'fluid': fluid_summary(c),
    }
    res['messages'] = _messages_bench(c, res)
    return res


def _messages_bench(c: Case, res: dict) -> list:
    m = []
    cond, op, ps = res['cond'], res['op'], res['passport']
    if cond['linked']:
        m.append({'level': 'info', 'text': f'Условия взяты из рабочей точки скважины: на приеме {cond["p_int"]:.0f} атм и {cond["t_int"]:.0f} °C, '
                                            f'дебит {_ru(cond["q"])} м³/сут. Черная точка на графиках и есть режим скважины.'})
    elif not cond['from_well'] and not (cond['p_int_user'] and cond['q_user']):
        m.append({'level': 'warn', 'text': f'Скважина с этим насосом не работает, взять условия неоткуда: давление на приеме принято {cond["p_int"]:.0f} атм, '
                                            'дебит подобран под номинальную подачу. Задайте их вручную.'})
    else:
        m.append({'level': 'info', 'text': 'Условия на приеме заданы вручную: насос считается отдельно от скважины, как на испытательном стенде.'})
    dp = op['dp']
    if op['locked']:
        m.append({'level': 'bad', 'text': f'Срыв подачи: газа на приеме {op["gas_int"] * 100:.0f}%, ступени не качают, и по модели насос запирает поток. '
                                           'Поднимите давление на приеме, увеличьте долю газа в затруб или смените тип насоса.'})
    elif dp < 0:
        m.append({'level': 'bad', 'text': f'Насос работает как сопротивление: отнимает {-dp:.0f} атм. Через него идет {op["q_mix_int"]:.0f} м³/сут смеси '
                                           f'при максимальной подаче {ps["q_max"]:.0f}.'})
    else:
        loss = 1.0 - dp / op['dp_nogas'] if op['dp_nogas'] > 0 else 0.0
        if loss > 0.02:
            m.append({'level': 'warn' if loss < 0.25 else 'bad',
                      'text': f'Газ отнимает {loss * 100:.0f}% перепада: {dp:.0f} атм вместо {op["dp_nogas"]:.0f} без поправки на газ. '
                              + (f'На первом шаге расчета ({_stage_step(int(c.stages))} ст) напор умножается на {_ru(op["k_int"], 2)}, дальше газ сжимается и растворяется.'
                                 if c.gas_sbs else f'Множитель {_ru(op["k_int"], 2)} взят по газу на приеме и применен ко всем ступеням.')})
        elif op['gas_int'] > 0.005:
            m.append({'level': 'ok', 'text': f'Газа на приеме {_ru(op["gas_int"] * 100)}%: на перепад давления он почти не влияет.'})
    if op['gas_int'] > res['gas_limit'] and not op['locked']:
        m.append({'level': 'bad', 'text': f'Газа на приеме {op["gas_int"] * 100:.0f}% при допустимых {res["gas_limit"] * 100:.0f}% для этого типа насоса.'})
    if op['zone'] == 'left':
        m.append({'level': 'warn', 'text': f'Левее рабочей зоны: через насос идет в среднем {op["q_mix_avg"]:.0f} м³/сут, зона начинается с {ps["q_opt_min"]:.0f}.'})
    elif op['zone'] == 'right':
        m.append({'level': 'warn', 'text': f'Правее рабочей зоны: через насос идет в среднем {op["q_mix_avg"]:.0f} м³/сут, зона заканчивается на {ps["q_opt_max"]:.0f}.'})
    if c.visc_corr and op['nu_int'] >= 5.0:
        m.append({'level': 'info', 'text': f'Вязкость смеси на приеме {op["nu_int"]:.0f} сСт: характеристика пересчитана на вязкость (поправка включается с 5 сСт).'})
    elif not c.visc_corr and op['nu_int'] >= 5.0:
        m.append({'level': 'warn', 'text': f'Вязкость смеси на приеме {op["nu_int"]:.0f} сСт, а поправка на вязкость выключена: напор и КПД завышены.'})
    if op['hot'] and not op['locked']:
        m.append({'level': 'warn', 'text': f'Расчетный нагрев {op["heat"]:.0f} °C. Модель считает, что все потери насоса греют поток, и не учитывает теплоотдачу: '
                                            'при малой подаче и низком КПД температура на выкиде завышена.'})
    return m


# --------------------------------------------------------------------------------------
# Сепарация газа на приеме насоса (вкладка «Сепарация»)
# --------------------------------------------------------------------------------------
FLOW_PATTERNS = {0: 'расслоенный', 1: 'переходный', 2: 'распределенный', 3: 'прерывистый'}  # карта Беггса-Брилла в зазоре
SEP_FREQS = (40.0, 50.0, 60.0)


def sep_point(c: Case, q: float, p_int: float, t_int: float, d_cas_mm: float | None = None, with_gs: bool = True) -> dict:
    """Сепарация на приеме при дебите жидкости q (на поверхности): обе модели естественной сепарации и газосепаратор."""
    feed = make_feed(c, q)
    f0 = feed.clone()
    f0.calc(p_int, t_int)
    ns = _natsep(c, feed, q, p_int, t_int, d_cas_mm)
    k_simple, k_mech = nat_ksep(ns, 0), nat_ksep(ns, 1)
    k_nat_calc = k_mech if c.nat_model == 1 else k_simple
    k_nat = c.k_nat_man / 100.0 if c.k_nat_man >= 0 else k_nat_calc
    f1 = feed_mod_after_separation(feed, p_int, t_int, k_nat)
    f1.calc(p_int, t_int)
    gas_nat = float(f1.gas_fraction_d)
    gas_before = float(f0.gas_fraction_d)
    k_gs_calc = gassep_ksep(c.gas_sep, gas_nat, q, c.freq) if (with_gs and gas_before > 0) else 0.0
    k_gs = (c.k_gs_man / 100.0 if c.k_gs_man >= 0 else k_gs_calc) if with_gs else 0.0
    k_tot = k_nat + (1.0 - k_nat) * k_gs
    if k_gs > 0:
        f2 = feed_mod_after_separation(feed, p_int, t_int, k_tot)
        f2.calc(p_int, t_int)
        gas_pump = float(f2.gas_fraction_d)
    else:
        gas_pump = gas_nat
    return {
        'q': float(q), 'k_simple': k_simple, 'k_mech': k_mech, 'k_nat': k_nat, 'k_gs': k_gs, 'k_tot': k_tot,
        'k_nat_calc': k_nat_calc, 'k_gs_calc': k_gs_calc, 'k_nat_user': c.k_nat_man >= 0, 'k_gs_user': c.k_gs_man >= 0,
        'gas_before': gas_before, 'gas_nat': gas_nat, 'gas_pump': gas_pump,
        'vsl': float(ns.vsl_msec), 'vsg': float(ns.vsg_msec), 'v_inf': float(ns.v_inf_msec(0)),
        'pattern': int(ns.flow_pattern), '_ns': ns, '_f0': f0,
    }


def _gs_in_range(t: int, g_perc: float, q: float, freq: float) -> dict:
    return {'g': gassep_mod.my_gmin(t) <= g_perc <= gassep_mod.my_gmax(t), 'q': gassep_mod.my_qmin(t) <= q <= gassep_mod.my_qmax(t),
            'f': gassep_mod.my_fmin(t) <= freq * 60.0 <= gassep_mod.my_fmax(t)}


def calc_sep(c: Case, pkv: float | None = None, n: int = 28) -> dict:
    """Вкладка «Сепарация»: баланс газа на приеме, естественная сепарация, газосепаратор."""
    cond = bench_conditions(c)
    p_int, t_int, q0 = cond['p_int'], cond['t_int'], cond['q']
    db = _get_pump_db(c)
    op = sep_point(c, q0, p_int, t_int)
    ns, f0 = op.pop('_ns'), op.pop('_f0')
    cond['k_sep'] = op['k_tot'] * 100.0
    cond['k_nat_calc'] = op['k_nat_calc'] * 100.0  # расчетные значения: с них стартует ручной ввод
    cond['k_gs_calc'] = op['k_gs_calc'] * 100.0
    fw = c.fw / 100.0
    q_oil = q0 * (1.0 - fw)

    # баланс газа, м3/сут в стандартных условиях
    rs = float(f0.rs_m3m3)
    free = max(q_oil * (c.rp_eff - rs), 0.0)
    balance = {
        'total': q_oil * c.rp_eff, 'dissolved': q_oil * min(rs, c.rp_eff), 'free': free,
        'ann_nat': free * op['k_nat'], 'ann_gs': free * (1.0 - op['k_nat']) * op['k_gs'], 'pump': free * (1.0 - op['k_tot']),
        'q_gas_rc': float(f0.q_gas_rcm3day), 'q_liq_rc': float(f0.q_liq_rcm3day), 'rs': rs,
    }

    # зависимости от дебита
    q_top = max(q0 * 1.5, db.rate_max_sm3day * c.freq / db.freq_hz, 20.0)
    qs = sorted(set(np.linspace(q_top * 0.02, q_top, n).tolist() + [q0]))
    pts = [sep_point(c, q, p_int, t_int) for q in qs]
    keys = ('k_simple', 'k_mech', 'k_nat', 'k_gs', 'k_tot', 'gas_before', 'gas_nat', 'gas_pump')
    curves = {k: [pt[k] for pt in pts] for k in keys}
    d_int_mm = ns.d_intake_m * 1000.0
    casings = []
    for name, d in CASING:
        if abs(d - c.d_cas) < 0.5 or d < d_int_mm + 8.0:
            continue
        casings.append({'name': name, 'd': d, 'k': [sep_point(c, q, p_int, t_int, d_cas_mm=d, with_gs=False)['k_nat_calc'] for q in qs]})

    # траектории пузырьков (механистическая модель)
    try:
        tr = marquez.tracks(ns)
    except Exception:
        tr = {'limit': [], 'captured': [], 'escaped': [], 'ri': ns.d_intake_m / 2, 'entry': None}
    rp_m = ns.d_intake_m / 2
    mm = lambda pts_: {'x': [(r - rp_m) * 1000.0 for _, r in pts_], 'y': [h * 100.0 for h, _ in pts_]}  # noqa: E731
    tracks = {'limit': mm(tr['limit']), 'captured': [mm(t) for t in tr['captured']], 'escaped': [mm(t) for t in tr['escaped']],
              'ri': (tr['ri'] - rp_m) * 1000.0, 'hi': tr['entry'][0] * 100.0 if tr.get('entry') else None, 'gap': round((ns.d_cas_m - ns.d_intake_m) / 2 * 1000.0, 2), 'h': H_INTAKE * 100.0}

    # газосепаратор: характеристика при условиях на его входе (после естественной сепарации)
    g_in = op['gas_nat']
    rank = []
    for t, name in GAS_SEP_NAMES.items():
        rng = _gs_in_range(t, g_in * 100.0, q0, c.freq)
        rank.append({'id': t, 'name': name, 'k': gassep_ksep(t, g_in, q0, c.freq), 'in_range': all(rng.values())})
    rank.sort(key=lambda x: (not x['in_range'], -x['k'], x['id']))  # сначала те, у кого режим внутри области испытаний
    show = c.gas_sep if c.gas_sep > 0 else 1  # газосепаратора нет: для примера показываем характеристику ГДНК5
    freqs = sorted(set(SEP_FREQS) | {round(c.freq, 1)})
    qmax_t = float(gassep_mod.my_qmax(show))
    gq = np.linspace(0.0, max(qmax_t * 1.25, q0 * 1.2), 46)
    gg = np.linspace(0.0, 0.9, 46)
    gf = np.linspace(30.0, 70.0, 41)
    gassep = {
        'id': show, 'name': GAS_SEP_NAMES[show], 'installed': c.gas_sep > 0, 'g_in': g_in, 'freqs': freqs,
        'k_op': gassep_ksep(show, g_in, q0, c.freq), 'in_range': _gs_in_range(show, g_in * 100.0, q0, c.freq),
        'range': {'g': [float(gassep_mod.my_gmin(show)), float(gassep_mod.my_gmax(show))],
                  'q': [float(gassep_mod.my_qmin(show)), qmax_t],
                  'f': [float(gassep_mod.my_fmin(show)) / 60.0, float(gassep_mod.my_fmax(show)) / 60.0]},
        'by_q': {'x': [float(v) for v in gq], 'k': [[gassep_ksep(show, g_in, float(v), f) for v in gq] for f in freqs]},
        'by_g': {'x': [float(v) * 100.0 for v in gg], 'k': [[gassep_ksep(show, float(v), q0, f) for v in gg] for f in freqs]},
        'by_f': {'x': [float(v) for v in gf], 'k': [gassep_ksep(show, g_in, q0, float(v)) for v in gf]},
    }

    res = {
        'mode': 'sep', 'case': c.to_dict(), 'cond': cond, 'op': op, 'balance': balance, 'q': [float(v) for v in qs], 'q_top': float(q_top),
        'curves': curves, 'casings': casings, 'tracks': tracks, 'gassep': gassep, 'rank': rank,
        'geom': {'d_cas': c.d_cas, 'd_intake': d_int_mm, 'pump': db.name},
        'nat_model': NAT_MODELS[c.nat_model], 'pattern': FLOW_PATTERNS.get(op['pattern'], ''),
        'gas_limit': gas_limit_frac(c.gas_model), 'gas_model': GAS_MODELS[c.gas_model], 'fluid': fluid_summary(c), 'pkv': None,
    }
    if pkv is not None:
        res['pkv'] = _sep_pkv(c, qs, p_int, t_int, max(0.05, min(0.95, float(pkv))))
    res['messages'] = _messages_sep(c, res)
    return res


def _sep_pkv(c: Case, qs: list, p_int: float, t_int: float, ratio: float) -> dict:
    """Периодический режим (ПКВ): сепарация за время работы и средняя за цикл по механистической модели из Unifloc.
    Дебит здесь это приток из пласта; насос работает долю времени ratio и откачивает еще и накопленное в затрубе."""
    k_work, k_avg = [], []
    for q in qs:
        ns = _natsep(c, make_feed(c, q), q, p_int, t_int)
        ns.pkv_ratio = ratio
        ns.d_tub_m = min((c.d_tub + 11.0) / 1000.0, ns.d_cas_m - 0.005)  # наружный диаметр НКТ: внутренний плюс две стенки
        try:
            kw, ka = marquez.ksep_pkv(ns)
        except Exception:
            kw, ka = 0.0, 0.0
        k_work.append(max(0.0, min(1.0, kw)))
        k_avg.append(max(0.0, min(1.0, ka)))
    q_cut = next((float(q) for q, k in zip(qs, k_work) if k <= 0.0), None)
    return {'ratio': ratio, 'k_work': k_work, 'k_avg': k_avg, 'q_cut': q_cut}


def _messages_sep(c: Case, res: dict) -> list:
    m = []
    cond, op, bal, gs = res['cond'], res['op'], res['balance'], res['gassep']
    pr = lambda v: _ru(v * 100.0, 0)  # noqa: E731
    if cond['linked'] or (cond['from_well'] and not (cond['p_int_user'] or cond['t_int_user'] or cond['q_user'])):
        m.append({'level': 'info', 'text': f'Условия взяты из рабочей точки скважины: на приеме {cond["p_int"]:.0f} атм и {cond["t_int"]:.0f} °C, '
                                            f'дебит {_ru(cond["q"])} м³/сут.'})
    elif not cond['from_well'] and not (cond['p_int_user'] and cond['q_user']):
        m.append({'level': 'warn', 'text': f'Скважина с этим насосом не работает, взять условия неоткуда: давление на приеме принято {cond["p_int"]:.0f} атм, '
                                            'дебит подобран под номинальную подачу. Задайте их вручную.'})
    else:
        m.append({'level': 'info', 'text': 'Условия на приеме заданы вручную.'})
    if bal['free'] <= 1e-6:
        m.append({'level': 'ok', 'text': 'Свободного газа на приеме нет: давление выше давления насыщения, весь газ растворен. Сепарировать нечего.'})
        return m
    ratio = op['vsl'] / op['v_inf'] if op['v_inf'] > 0 else 0.0
    m.append({'level': 'info', 'text': f'Жидкость идет по зазору между колонной и насосом со скоростью {_ru(op["vsl"], 2)} м/с, пузырьки всплывают '
                                        f'со скоростью {_ru(op["v_inf"], 2)} м/с. Естественная сепарация зависит от отношения этих скоростей ({_ru(ratio, 2)}): '
                                        f'по модели в затруб уходит {pr(op["k_nat_calc"])}% свободного газа.'})
    if op['k_nat_user']:
        m.append({'level': 'warn', 'text': f'Коэффициент естественной сепарации задан вручную: {pr(op["k_nat"])}% (по модели {pr(op["k_nat_calc"])}%). '
                                            'Он действует во всем стенде: в расчете скважины, насоса и затруба. От дебита он теперь не зависит.'})
    if abs(op['k_simple'] - op['k_mech']) > 0.08:
        m.append({'level': 'warn', 'text': f'Модели расходятся: упрощенная дает {pr(op["k_simple"])}%, механистическая {pr(op["k_mech"])}%. '
                                            f'В расчете скважины сейчас {"механистическая" if c.nat_model == 1 else "упрощенная"}.'})
    lim = res['gas_limit']
    if op['k_gs_user']:
        calc_txt = f'по характеристике {gs["name"]} было бы {pr(op["k_gs_calc"])}%' if c.gas_sep > 0 else 'тип газосепаратора не выбран'
        m.append({'level': 'warn', 'text': f'Коэффициент газосепаратора задан вручную: {pr(op["k_gs"])}% ({calc_txt}). Всего в затруб уходит '
                                            f'{pr(op["k_tot"])}%, в насос попадает {pr(op["gas_pump"])}% газа по объему.'})
    elif c.gas_sep > 0:
        rng = gs['in_range']
        if op['k_gs'] > 0:
            m.append({'level': 'ok', 'text': f'Газосепаратор {gs["name"]} снимает {pr(op["k_gs"])}% газа, дошедшего до него. Всего в затруб уходит '
                                              f'{pr(op["k_tot"])}%, в насос попадает {pr(op["gas_pump"])}% газа по объему.'})
        else:
            m.append({'level': 'bad', 'text': f'Газосепаратор {gs["name"]} в этих условиях по модели ничего не снимает.'})
        out = []
        if not rng['q']:
            out.append(f'дебит {_ru(cond["q"], 0)} м³/сут при испытанных {gs["range"]["q"][0]:.0f}–{gs["range"]["q"][1]:.0f}')
        if not rng['g']:
            out.append(f'газ на входе {pr(gs["g_in"])}% при испытанных {gs["range"]["g"][0]:.0f}–{gs["range"]["g"][1]:.0f}%')
        if not rng['f']:
            out.append(f'частота {_ru(c.freq, 0)} Гц при испытанных {gs["range"]["f"][0]:.0f}–{gs["range"]["f"][1]:.0f} Гц')
        if out:
            m.append({'level': 'warn', 'text': 'Режим вне области стендовых испытаний этого газосепаратора: ' + '; '.join(out)
                                                + '. Коэффициент получен продолжением характеристики за ее границы.'})
    else:
        m.append({'level': 'info', 'text': f'Газосепаратора нет: в насос попадает {pr(op["gas_pump"])}% газа по объему. '
                                            f'Характеристика {gs["name"]} показана для примера.'})
    if op['gas_pump'] > lim:
        m.append({'level': 'bad', 'text': f'Газа в насосе {pr(op["gas_pump"])}% при допустимых {pr(lim)}% для выбранного типа насоса.'})
    elif op['gas_before'] > lim:
        m.append({'level': 'ok', 'text': f'Без сепарации в насос шло бы {pr(op["gas_before"])}% газа, это выше допустимых {pr(lim)}%. Сепарация укладывает режим в предел.'})
    pk = res['pkv']
    if pk:
        cut = f' При притоке больше {_ru(pk["q_cut"], 0)} м³/сут нисходящий поток из затруба уносит газ в насос, и сепарации за время работы нет.' if pk['q_cut'] else ''
        m.append({'level': 'info', 'text': f'ПКВ: насос работает {pr(pk["ratio"])}% времени и откачивает еще и жидкость, накопленную в затрубе.{cut} '
                                            'Это только оценка сепарации: периодического режима в расчете скважины пока нет.'})
    return m


PARAMS = [
    # key, название, ед., min, max, step, группа, тип вариации для торнадо, масштаб абсолютной вариации
    ('p_res', 'Пластовое давление', 'атм', 50, 400, 1, 'Пласт', 'rel', None),
    ('pi', 'Продуктивность', 'м³/сут/атм', 0.05, 5, 0.05, 'Пласт', 'rel', None),
    ('fw', 'Обводненность', '%', 0, 99, 1, 'Флюид', 'abs', 50.0),
    ('rsb', 'Газосодержание', 'м³/м³', 5, 400, 5, 'Флюид', 'rel', None),
    ('rp', 'Газовый фактор', 'м³/м³', 5, 1000, 5, 'Флюид', None, None),
    ('rho_oil', 'Плотность нефти', 'кг/м³', 750, 980, 5, 'Флюид', None, None),
    ('gamma_gas', 'Плотность газа по воздуху', '', 0.55, 1.2, 0.01, 'Флюид', None, None),
    ('rho_wat', 'Плотность воды', 'кг/м³', 1000, 1200, 5, 'Флюид', None, None),
    ('pb', 'Давление насыщения', 'атм', 10, 400, 1, 'Флюид', None, None),
    ('bob', 'Объемный коэф. при Pнас', 'м³/м³', 1.01, 2.5, 0.01, 'Флюид', None, None),
    ('muob', 'Вязкость нефти при Pнас', 'сП', 0.1, 100, 0.01, 'Флюид', None, None),
    ('t_cal', 'Температура калибровки', '°C', 20, 150, 1, 'Флюид', None, None),
    ('t_res', 'Пластовая температура', '°C', 20, 150, 1, 'Флюид', None, None),
    ('t_wh', 'Температура на устье', '°C', 0, 60, 1, 'Флюид', None, None),
    ('t_amb', 'Температура породы у поверхности', '°C', -5, 40, 1, 'Скважина', None, None),
    ('t_days', 'Время работы после запуска', 'сут', 0.5, 365, 0.5, 'Скважина', None, None),
    ('k_form', 'Теплопроводность породы', 'Вт/м/°C', 0.5, 6, 0.05, 'Скважина', None, None),
    ('c_form', 'Теплоемкость породы', 'Дж/кг/°C', 100, 2000, 10, 'Скважина', None, None),
    ('rho_form', 'Плотность породы', 'кг/м³', 1800, 4500, 50, 'Скважина', None, None),
    ('k_cem', 'Теплопроводность цемента', 'Вт/м/°C', 0.3, 8, 0.05, 'Скважина', None, None),
    ('k_tub', 'Теплопроводность стали НКТ', 'Вт/м/°C', 10, 60, 1, 'Скважина', None, None),
    ('k_cas', 'Теплопроводность стали колонны', 'Вт/м/°C', 10, 60, 1, 'Скважина', None, None),
    ('h_liq', 'Теплоотдача через затруб с жидкостью', 'Вт/м²/°C', 10, 800, 5, 'Скважина', None, None),
    ('h_gas', 'Теплоотдача через затруб с газом', 'Вт/м²/°C', 1, 60, 0.5, 'Скважина', None, None),
    ('h_conv', 'Теплоотдача от потока к стенке', 'Вт/м²/°C', 20, 1500, 10, 'Скважина', None, None),
    ('p_wh', 'Устьевое давление', 'атм', 2, 60, 1, 'Скважина', 'rel', None),
    ('choke_d', 'Диаметр штуцера', 'мм', 2, 30, 0.5, 'Скважина', None, None),
    ('p_line', 'Линейное давление', 'атм', 1, 60, 1, 'Скважина', None, None),
    ('h_perf', 'Глубина перфорации', 'м', 800, 3500, 50, 'Скважина', None, None),
    ('d_tub', 'Внутр. диаметр НКТ', 'мм', 40, 100, 1, 'Скважина', 'rel', None),
    ('stages', 'Число ступеней', 'шт', 20, 600, 5, 'ЭЦН', 'rel', None),
    ('freq', 'Частота', 'Гц', 30, 70, 0.5, 'ЭЦН', 'rel', None),
    ('h_pump', 'Глубина спуска насоса', 'м', 300, 3400, 25, 'ЭЦН', 'rel', None),
    ('p_cas', 'Затрубное давление', 'атм', 1, 60, 1, 'ЭЦН', None, None),
    ('motor_p', 'Мощность ПЭД', 'кВт', 8, 400, 1, 'Стенд', None, None),
    ('motor_u', 'Напряжение ПЭД', 'В', 400, 2500, 50, 'Стенд', None, None),
    ('u_surf', 'Напряжение на устье', 'В', 300, 3500, 10, 'Стенд', None, None),
    ('b_pint', 'Давление на приеме', 'атм', 5, 300, 1, 'Стенд', None, None),
    ('b_tint', 'Температура на приеме', '°C', 10, 150, 1, 'Стенд', None, None),
    ('b_q', 'Дебит жидкости', 'м³/сут', 1, 2000, 1, 'Стенд', None, None),
    ('b_sep', 'Газ в затруб', '%', 0, 100, 1, 'Стенд', None, None),
    ('k_nat_man', 'Kсеп естественной', '%', 0, 100, 1, 'Стенд', None, None),
    ('k_gs_man', 'Kсеп газосепаратора', '%', 0, 100, 1, 'Стенд', None, None),
]
PARAM_BY_KEY = {p[0]: p for p in PARAMS}
ESP_ONLY = {'stages', 'freq', 'h_pump', 'p_cas'}
FLUID_KEYS = ('fw', 'rsb', 'rp', 'rho_oil', 'gamma_gas', 'rho_wat', 'pvt_corr', 'pb', 'bob', 'muob', 't_cal', 't_res', 't_wh', 'p_res')
NOT_FLUID = tuple(f.name for f in fields(Case) if f.name not in FLUID_KEYS)
MOTOR_KEYS = ('motor_p', 'motor_u', 'u_surf', 'cable_s')  # электрическая часть: на расчет скважины и насоса не влияет
AUTO_KEYS = {'rp', 'pb', 'bob', 'muob', 't_cal', 'b_pint', 'b_tint', 'b_q', 'b_sep', 'k_nat_man', 'k_gs_man', 'motor_p', 'motor_u', 'u_surf', 'choke_d'}  # 0 означает «взять из корреляции» (для rp: равен газосодержанию)


def _vary(c: Case, key: str, delta: float) -> tuple[float, float]:
    spec = PARAM_BY_KEY[key]
    base = float(getattr(c, key))
    if spec[7] == 'abs':
        lo, hi = base - delta * spec[8], base + delta * spec[8]
    else:
        lo, hi = base * (1 - delta), base * (1 + delta)
    lo, hi = max(lo, spec[3]), min(hi, spec[4])
    if key == 'h_pump':
        hi = min(hi, c.h_perf - 20.0)
    if key == 'stages':
        lo, hi = round(lo), round(hi)
    return lo, hi


def calc_sensitivity(c: Case, delta: float = 0.2) -> dict:
    """Торнадо: каждый параметр по очереди отклоняем вниз и вверх, остальные держим на базе."""
    delta = max(0.02, min(0.5, float(delta)))
    base = solve(c)
    rows = []
    for spec in PARAMS:
        key = spec[0]
        if spec[7] is None or (key in ESP_ONLY and c.lift != 'esp'):
            continue
        lo, hi = _vary(c, key, delta)
        d = c.to_dict()
        d[key] = lo
        r_lo = solve(Case.from_dict(d))
        d[key] = hi
        r_hi = solve(Case.from_dict(d))
        rows.append({
            'key': key, 'name': spec[1], 'unit': spec[2],
            'base': float(getattr(c, key)), 'lo': lo, 'hi': hi,
            'q_liq_lo': r_lo['q_liq'], 'q_liq_hi': r_hi['q_liq'],
            'q_oil_lo': r_lo['q_oil'], 'q_oil_hi': r_hi['q_oil'],
            'ok_lo': r_lo['ok'], 'ok_hi': r_hi['ok'],
        })
    rows.sort(key=lambda r: -abs(r['q_liq_hi'] - r['q_liq_lo']))
    return {'mode': c.lift, 'delta': delta, 'base': base, 'rows': rows, 'case': c.to_dict()}


def calc_family(c: Case, key: str, values: list) -> dict:
    """Семейство кривых: один параметр принимает несколько значений, остальные на базе."""
    out = []
    for v in values[:9]:
        d = c.to_dict()
        d[key] = v
        ci = Case.from_dict(d)
        r = calc_esp(ci, n=13, with_profile=False) if ci.lift == 'esp' else calc_natural(ci, n=20, with_profile=False)
        op = r['op']
        out.append({
            'value': getattr(ci, key),
            'q': r['curves']['q'],
            'ipr': r['curves']['ipr'],
            'vlp': r['curves']['vlp'],
            'q_aof': r['q_aof'],
            'pb': r['pb'],
            'op': None if op is None else {k: op[k] for k in ('q_liq', 'q_oil', 'p_wf')},
        })
    name = CORR_PARAM[1] if key == 'corr' else PARAM_BY_KEY[key][1]
    unit = '' if key == 'corr' else PARAM_BY_KEY[key][2]
    return {'mode': c.lift, 'key': key, 'name': name, 'unit': unit, 'items': out, 'case': c.to_dict()}


CORR_PARAM = ('corr', 'Корреляция многофазного потока')

TUBING = [  # условный диаметр НКТ, внутренний диаметр
    ('НКТ 60 мм (внутр. 50.3)', 50.3),
    ('НКТ 73 мм (внутр. 62)', 62.0),
    ('НКТ 89 мм (внутр. 76)', 76.0),
    ('НКТ 102 мм (внутр. 88.6)', 88.6),
    ('НКТ 114 мм (внутр. 100.3)', 100.3),
]
CASING = [
    ('ЭК 140 мм (внутр. 124)', 124.0),
    ('ЭК 146 мм (внутр. 130)', 130.0),
    ('ЭК 168 мм (внутр. 150)', 150.0),
    ('ЭК 178 мм (внутр. 159)', 159.0),
]
# Газосепараторы: 20 отечественных типов из 29 в CESPGasSep (стендовые испытания, полином по доле газа, подаче и частоте).
# Отечественные обозначения записаны кириллицей, в unfpy и VBA они латиницей.
GAS_SEP_NAMES = {
    1: 'ГДНК5', 2: 'ВГСА (вихревой)', 3: 'ГДНК5А', 4: 'ГСА5-1', 5: 'ГСА5-3', 6: 'ГСА5-4', 7: 'ГСАН-5А', 8: 'ГСД-5А', 9: 'ГСД5',
    10: '3МНГБ5', 11: '3МНГБ5А', 12: '3МНГДБ5', 13: '3МНГДБ5А', 14: 'МНГСЛ5А-М', 15: 'МНГСЛ5А-ТМ', 16: 'МНГСЛ5-М',
    17: 'МНГСЛ5-ТМ', 18: 'МНГСЛМ 5', 19: 'МНГД 5', 20: 'ГСИК 5А',
}
# Типы 21-29 (338DSR, 400GSR, 400GSV, 400GSVHV, 538 GSR, 538 GSVHV, 400FSR, 513GRS, 675HRS) в стенд не выведены:
# их полиномы внутри заявленной рабочей области дают больше 100% (107-132% в пробных точках), и результат обрезается до 100%.


def gas_sep_list() -> list:
    out = [{'id': 0, 'name': 'Нет'}]
    for t, name in GAS_SEP_NAMES.items():
        out.append({'id': t, 'name': name, 'g': [float(gassep_mod.my_gmin(t)), float(gassep_mod.my_gmax(t))],
                    'q': [float(gassep_mod.my_qmin(t)), float(gassep_mod.my_qmax(t))],
                    'f': [float(gassep_mod.my_fmin(t)) / 60.0, float(gassep_mod.my_fmax(t)) / 60.0]})
    return out


# Названия без слова «скважина»: оно стоит в подписи списка, а длинное название в список (244 пикселя) не помещается.
# Затрубное давление: по умолчанию 10 атм, равно линейному (газ из затруба уходит в линию через обратный клапан).
# В двух скважинах, которые способны фонтанировать (young, gassy), при таком давлении столб нефти с газом в затрубе
# доходит до устья при любом насосе из базы: динамического уровня нет, скважина работала бы и по затрубу. Там задано
# 35 и 40 атм (затруб прикрыт, давление держится выше линейного), чтобы уровень был в каждом примере с насосом.
# Подбор насоса, числа ступеней и глубины спуска уровня при 10-15 атм не дает (перебор в v0.22.10, см. README).
# На фонтанный режим затрубное давление не влияет.
PRESETS = [
    {
        'id': 'young', 'name': 'Фонтанная',
        'note': 'Высокое пластовое давление, воды почти нет. Фонтанирует сама.',
        'case': {'p_res': 250, 'pi': 1.0, 'fw': 10, 'rsb': 100, 'h_perf': 2000, 'd_tub': 62, 'p_wh': 20, 'p_cas': 35},
    },
    {
        'id': 'watered', 'name': 'Обводненная с ЭЦН',
        'note': 'Та же скважина через годы: давление упало, обводненность выросла. Фонтан прекратился, работает ЭЦН5-100.',
        'case': {'p_res': 190, 'pi': 1.0, 'fw': 70, 'rsb': 100, 'h_perf': 2000, 'd_tub': 62, 'p_wh': 20,
                 'pump_id': '1007', 'stages': 220, 'freq': 50, 'h_pump': 1600},
    },
    {
        'id': 'gassy', 'name': 'С высоким газовым фактором',
        'note': 'Газа много: скважина фонтанирует, ЭЦН5-125 с газосепаратором на 2200 м добавляет дебит. '
                'Задание: уберите газосепаратор и поднимите насос до 1300 м.',
        'case': {'p_res': 270, 'pi': 0.8, 'fw': 20, 'rsb': 160, 'h_perf': 2400, 'd_tub': 62, 'p_wh': 25,
                 'pump_id': '737', 'stages': 300, 'freq': 50, 'h_pump': 2200, 'gas_sep': 1, 'p_cas': 40},
    },
    {
        'id': 'low', 'name': 'Малодебитная',
        'note': 'Низкая продуктивность, ЭЦН5-20. Задание: поставьте ЭЦН5-25 на 400 ступеней и сравните забойное давление и погружение.',
        'case': {'p_res': 180, 'pi': 0.15, 'fw': 40, 'rsb': 60, 'h_perf': 2200, 'd_tub': 62, 'p_wh': 15,
                 'pump_id': '1003', 'stages': 350, 'freq': 50, 'h_pump': 2000},
    },
    {
        'id': 'big', 'name': 'Высокодебитная обводненная',
        'note': 'Высокая продуктивность, 90% воды.',
        'case': {'p_res': 210, 'pi': 4.0, 'fw': 90, 'rsb': 80, 'h_perf': 1900, 'd_tub': 76, 'd_cas': 150, 'p_wh': 18,
                 'pump_id': '753', 'stages': 180, 'freq': 50, 'h_pump': 1500},
    },
]


def meta() -> dict:
    from stand import __version__
    from stand._unfpy import HAS_NUMBA, UNFPY_VERSION

    return {
        'version': __version__,
        'unfpy_version': UNFPY_VERSION,
        'numba': bool(HAS_NUMBA),
        'defaults': Case().to_dict(),
        'params': [
            {'key': p[0], 'name': p[1], 'unit': p[2], 'min': p[3], 'max': p[4], 'step': p[5], 'group': p[6],
             'tornado': p[7] is not None, 'auto': p[0] in AUTO_KEYS}
            for p in PARAMS
        ],
        'correlations': [{'id': k, 'name': v} for k, v in CORRELATIONS.items()],
        'pvt_sets': [{'id': k, 'name': v} for k, v in PVT_SETS.items()],
        'tubing': [{'name': n, 'd': d} for n, d in TUBING],
        'casing': [{'name': n, 'd': d} for n, d in CASING],
        'gas_separators': gas_sep_list(),
        'nat_models': [{'id': k, 'name': v} for k, v in NAT_MODELS.items()],
        'ann_models': [{'id': k, 'name': v} for k, v in ANN_MODELS.items()],
        't_models': [{'id': k, 'name': v} for k, v in T_MODELS.items()],
        'gas_models': [{'id': k, 'name': v, 'limit': GAS_LIMITS[k]} for k, v in GAS_MODELS.items()],
        'pumps': pump_list(),
        'presets': PRESETS,
        'motor_eff': MOTOR_EFF,
        'cables': [{'id': k, 'name': f'3 x {k} мм²' + (' (как в Unifloc)' if k == 16 else '')} for k in (10, 16, 25, 35)],
        'gas_limit': GAS_LIMIT,
        'gas_lock': GAS_LOCK,
    }


def _tub_feed(c: Case, q: float, op: dict | None) -> Feed:
    """Поток в НКТ у устья: для ЭЦН без газа, ушедшего в затруб (доля сепарации берется из рабочей точки)."""
    f = make_feed(c, q)
    if c.lift == 'esp' and op and op.get('k_tot') and op.get('p_int'):
        try:
            return feed_mod_after_separation(f, float(op['p_int']), c.t_at(c.h_pump), float(op['k_tot']))
        except Exception:
            return f
    return f


def wellhead_info(c: Case, res: dict) -> dict:
    """Что происходит на устье в рабочей точке: давление и, если есть штуцер, режим истечения."""
    op = res.get('op')
    out = {'choke': c.choke_d > 0, 'd': c.choke_d, 'p_line': c.p_line, 'p_wh': c.p_wh, 'critical': False}
    if c.choke_d > 0 and op:
        st = choke_state(c, op['q_liq'], _tub_feed(c, op['q_liq'], op), t_wh=op.get('t_wh') if c.t_model == 1 else None)
        out.update({'p_wh': st['p_buf'], 'critical': st['critical'], 'q_max': st['q_max'], 'ratio_crit': st['ratio_crit'],
                    'v_sonic': st['v_sonic'], 'dp': st['p_buf'] - c.p_line})
    return out


CHOKE_SERIES = (3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 15.0, 20.0)


def _wellhead_avail(c: Case, q: float, pb: float) -> tuple:
    """Давление и температура, с которыми поток дебита q приходит на устье: от пласта вверх (приток, труба, насос)."""
    p_wf = ipr_pwf(q, c.p_res, pb, c.pi, c.fw)
    t = c.t_wh_set
    if p_wf <= P_MIN:
        return None, t
    try:
        if c.lift == 'esp':
            up = esp_chain_up(c, q, p_wf)
            p = None if up is None else up['p_wh']
            if up is not None and c.t_model == 1:
                t = up['t_wh']
        elif c.t_model == 1:
            p, tt = pipe_up_heat(make_feed(c, q), c.h_perf, c.d_tub, p_wf, t_inflow(c, q, pb), c.corr, heat_env(c))
            t = tt.top
        else:
            p = pipe_up(make_feed(c, q), c.h_perf, c.d_tub, p_wf, c.t_wh_set, c.t_res, c.corr)
    except Exception:
        p = None
    return (float(p) if p is not None and math.isfinite(p) and p > 0.5 else None), float(t)


def _cross(q: list, avail: list, need: list) -> tuple | None:
    """Устойчивая рабочая точка на устье: самое правое пересечение, где левее давления хватает, а правее нет."""
    best = None
    for i in range(len(q) - 1):
        a0, a1, n0, n1 = avail[i], avail[i + 1], need[i], need[i + 1]
        if None in (a0, a1, n0, n1):
            continue
        f0, f1 = a0 - n0, a1 - n1
        if f0 >= 0 > f1:
            t = f0 / (f0 - f1)
            best = (q[i] + t * (q[i + 1] - q[i]), n0 + t * (n1 - n0))
    return best


def calc_choke(c: Case, n: int = 14) -> dict:
    """Вкладка «Штуцер»: узел на устье, регулировочная кривая, характеристика штуцера."""
    res = calc(c)
    op = res['op']
    pb = bubble_point(c)
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    free = calc(replace(c, choke_d=0.0, p_wh=c.p_line))   # без штуцера: на устье сразу линейное давление
    op_free = free['op']
    # со штуцером заданное давление на устье в расчет не входит, но кривая оттока при нем была на графике забоя до установки
    # штуцера. Оставляем ее ориентиром: без профиля и на редкой сетке дебитов, чтобы не удлинять расчет вкладки
    vlp_set = None
    if c.choke_d > 0 and c.p_wh > c.p_line + 0.05:
        c_set = replace(c, choke_d=0.0)
        r_set = calc_esp(c_set, n=10, with_profile=False) if c.lift == 'esp' else calc_natural(c_set, n=16, with_profile=False)
        o_set = r_set.get('op')
        vlp_set = {'q': r_set['curves']['q'], 'p': r_set['curves']['vlp'], 'p_wh': c.p_wh,
                   'op': None if not o_set else {'q_liq': o_set['q_liq'], 'p_wf': o_set['p_wf']}}
    # штуцер, равноценный заданному устьевому давлению: при дебите рабочей точки и линейном давлении перед ним ровно p_wh
    equiv = None
    if c.choke_d <= 0 and op and c.p_wh > c.p_line + 0.05:
        f_op = _tub_feed(c, op['q_liq'], op)
        t_op = op.get('t_wh', c.t_wh_set) if c.t_model == 1 else c.t_wh_set
        gap = lambda d: choke_state(c, op['q_liq'], f_op, d, t_wh=t_op)['p_buf'] - c.p_wh  # noqa: E731
        try:
            if gap(1.0) > 0.0 > gap(30.0):   # 30 мм: наибольший диаметр, который можно задать в стенде
                d_eq = float(brentq(gap, 1.0, 30.0, xtol=0.001))
                equiv = {'d': d_eq, 'critical': choke_state(c, op['q_liq'], f_op, d_eq, t_wh=t_op)['critical']}
        except Exception:
            equiv = None
    # без штуцера выделенная кривая, отметка на регулировочной кривой и характеристика строятся для равноценного штуцера:
    # так они описывают текущий режим. Если его нет (давление на устье не выше линейного, скважина не работает),
    # выделять нечего: d_show = None, характеристики нет. Условный пример не подставляется.
    d_show = c.choke_d if c.choke_d > 0 else (round(equiv['d'], 1) if equiv else None)
    qs = [float(v) for v in np.linspace(0.04, 0.97, n) * q_aof]
    at = [_wellhead_avail(c, q, pb) for q in qs]
    avail, t_whs = [a[0] for a in at], [a[1] for a in at]  # температура на устье: заданная или, в расчетной модели, своя для каждого дебита
    feeds = [_tub_feed(c, q, op or op_free) for q in qs]
    series = sorted(set(CHOKE_SERIES) | ({float(d_show)} if d_show else set()))
    cap = 1.6 * max([v for v in avail if v is not None] + [c.p_line * 2.0])
    curves, reg = [], []
    for d in series:
        st = [choke_state(c, q, f, d, t_wh=t) for q, f, t in zip(qs, feeds, t_whs)]
        need = [x['p_buf'] if x['p_buf'] < choke_mod.P_MAX - 1 else None for x in st]
        x = _cross(qs, [v if v is not None else 0.0 for v in avail], need)  # где скважина не доносит поток до устья, давление считаем нулевым
        crit = None
        if x:
            k = min(range(len(qs)), key=lambda i: abs(qs[i] - x[0]))
            crit = st[k]['critical']
        curves.append({'d': d, 'p': [v if v is not None and v <= cap * 1.5 else None for v in need]})
        reg.append({'d': d, 'q': x[0] if x else None, 'p_wh': x[1] if x else None, 'critical': crit, 'current': abs(d - c.choke_d) < 1e-9})
    # характеристика штуцера: дебит от давления за ним при давлении до штуцера как в рабочей точке
    wh = res['wellhead']
    char = None
    if d_show:
        q_ref = (op or op_free or {}).get('q_liq') or 0.5 * q_aof
        p_u = wh['p_wh'] if (c.choke_d > 0 and op) else c.p_wh if equiv else (dict(zip([r['d'] for r in reg], reg))[float(d_show)]['p_wh'] or c.p_wh)
        f_ref = _tub_feed(c, q_ref, op or op_free)
        t_ref = (op or op_free or {}).get('t_wh', c.t_wh_set) if c.t_model == 1 else c.t_wh_set
        ch = choke_mod.Choke(f_ref.clone(), d_show, CHOKE_PIPE_MM)
        char = {'p_u': float(p_u), 'd': d_show, 'ratio': [], 'q': []}
        for k in range(0, 41):
            rr = 1.0 - 0.025 * k
            try:
                char['q'].append(float(ch.q_liq(p_u, max(rr, 0.0) * p_u, t_ref)))
                char['ratio'].append(rr)
            except Exception:
                pass
        char.update({'ratio_crit': float(ch.p_ratio_crit), 'q_max': float(ch.q_liq_max), 'v_sonic': float(ch.sonic_vel_msec)})
    out = {
        'mode': 'choke', 'case': c.to_dict(), 'lift': c.lift, 'op': op, 'wellhead': wh, 'fluid': res['fluid'], 'q_aof': q_aof, 'equiv': equiv,
        'free': None if op_free is None else {'q_liq': op_free['q_liq'], 'p_wf': op_free['p_wf']},
        'q': qs, 'avail': avail, 'curves': curves, 'reg': reg, 'char': char, 'd_show': d_show,
        'ipr': res['curves']['ipr_full'], 'vlp': {'q': res['curves']['q'], 'p': res['curves']['vlp']},
        'vlp_free': {'q': free['curves']['q'], 'p': free['curves']['vlp']}, 'vlp_set': vlp_set,
        'chain': {'p_res': c.p_res, 'p_wf': op['p_wf'] if op else None, 'p_wh': wh['p_wh'] if op else None, 'p_line': c.p_line,
                  'p_int': op.get('p_int') if op else None, 'p_dis': op.get('p_dis') if op else None},
    }
    out['messages'] = _messages_choke(c, out)
    return out


def _messages_choke(c: Case, r: dict) -> list:
    out = []
    add = lambda level, text: out.append({'level': level, 'text': text})  # noqa: E731
    op, wh, fr = r['op'], r['wellhead'], r['free']
    if c.choke_d <= 0:
        add('info', f'Штуцер не установлен: давление на устье задано числом ({c.p_wh:.0f} атм). Включите штуцер слева (метка под «Диаметр штуцера»), '
                    'и устьевое давление будет считаться от линейного.')
        eq = r.get('equiv')
        if eq:
            add('info', f'Заданные {c.p_wh:.0f} атм на устье при линейном давлении {c.p_line:.0f} атм соответствуют штуцеру {r["d_show"]:.1f} мм '
                        f'(истечение {"критическое" if eq["critical"] else "докритическое"}). Выделенная кривая на узле устья, отметка на графике диаметров '
                        'и характеристика построены для него. Без штуцера линейное давление в расчет режима не входит.')
        elif op is None:
            add('info', f'При заданных {c.p_wh:.0f} атм на устье скважина не работает: равноценный штуцер не определяется, характеристика не строится.')
        elif c.p_wh > c.p_line + 0.05:
            add('info', f'Давление на устье {c.p_wh:.0f} атм почти равно линейному {c.p_line:.0f} атм: такой перепад меньше, чем на штуцере 30 мм. '
                        'Скважина работает практически прямо в линию.')
        elif abs(c.p_wh - c.p_line) <= 0.05:
            add('info', f'Давление на устье равно линейному ({c.p_line:.0f} атм): скважина работает прямо в линию.')
        elif c.p_wh < c.p_line:
            add('warn', f'Давление на устье {c.p_wh:.0f} атм ниже линейного {c.p_line:.0f} атм: в такую линию скважина работать не может. '
                        'Без штуцера линейное давление в расчет режима не входит, проверьте оба значения.')
    elif op is None:
        add('bad', f'Со штуцером {c.choke_d:g} мм скважина не работает: давления на устье не хватает, чтобы продавить такой дебит через штуцер. '
                   'Попробуйте диаметр больше.')
    else:
        if wh['critical']:
            add('warn', f'Истечение критическое: скорость в штуцере звуковая ({wh["v_sonic"]:.0f} м/с). Дебит не зависит от давления в линии: '
                        'так скважину защищают от колебаний давления в сборе.')
        else:
            add('ok', f'Истечение докритическое: перепад на штуцере {wh["dp"]:.1f} атм, дебит зависит от давления в линии.')
        if fr and fr['q_liq'] > 0:
            loss = 1.0 - op['q_liq'] / fr['q_liq']
            add('info', f'Без штуцера (сразу в линию {c.p_line:.0f} атм) скважина дала бы {fr["q_liq"]:.1f} м³/сут. Штуцер снимает {loss * 100:.0f}% дебита.')
        vs = r.get('vlp_set')
        if vs:
            add('info', f'На графике забоя три кривые оттока: со штуцером {c.choke_d:g} мм (режим скважины), при давлении на устье, равном линейному '
                        f'({c.p_line:.0f} атм), и тонкая при {c.p_wh:.0f} атм, заданных до установки штуцера'
                        + (f' ({vs["op"]["q_liq"]:.1f} м³/сут). ' if vs['op'] else ' (скважина при них не работает). ')
                        + 'Со штуцером заданное давление на устье в расчет не входит: оно считается от линейного.')
    if c.lift == 'esp':
        add('info', 'Скважина с ЭЦН: через штуцер идет поток из НКТ, газ из затруба уходит в линию мимо штуцера. '
                    'Доля сепарации для кривых взята из рабочей точки.')
    add('info', 'Модель штуцера: Перкинс, перенос класса Cchoke из Unifloc VBA. Труба до и после штуцера 70 мм, коэффициент расхода 0.826.')
    return out


# --------------------------------------------------------------------------------------
# Вкладка «Температура»
# --------------------------------------------------------------------------------------
WARM_DAYS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0, 90.0)


def _temp_state(c: Case, pb: float) -> dict:
    """Рабочая точка и температура по стволу для модели температуры, выбранной в c."""
    out = {'model': c.t_model, 'ok': False}
    try:
        st = solve_esp(c, pb) if c.lift == 'esp' else solve_natural(c, pb)
    except Exception:
        st = None
    if st is None:
        return out
    q = st['q']
    out.update({'ok': True, 'q': q, 'p_wf': st['p_wf'], 't_wh': st['t_wh'], 't_wf': st['t_wf']})
    if c.lift == 'esp':
        out.update({'t_int': st['t_int'], 't_dis': st['t_dis'], 'p_int': st['p_int'], 'limit': st.get('limit')})
        if c.t_model == 1:
            tc, tt = st['_tt_cas'], st['_tt_tub']
            h = [float(v) for v in tt.l] + [c.h_pump + float(v) for v in tc.l]
            t = [float(v) for v in tt.t] + [float(v) for v in tc.t]
            out['h_lev'] = st['h_lev']
        else:
            h, t = [0.0, c.h_pump, c.h_pump, c.h_perf], [st['t_wh'], st['t_dis'], st['t_int'], c.t_res]
            out['h_lev'] = min(c.h_pump, max(0.0, float(annulus(c, st['p_int'], q, st['t_int'])['h_dyn'])))
    elif c.t_model == 1:
        tt = nat_heat(c, q)['tt']
        h, t = [float(v) for v in tt.l], [float(v) for v in tt.t]
    else:
        h, t = [0.0, c.h_perf], [c.t_wh_set, c.t_res]
    if c.t_model == 1:  # ступенька у забоя: от температуры на забое до пластовой
        h, t = list(h) + [c.h_perf], list(t) + [c.t_res]
    out['prof'] = {'h': h, 't': t}
    return out


def calc_temp(c: Case, n: int = 13) -> dict:
    """Вкладка «Температура»: две модели рядом, температура на устье от дебита и от времени работы."""
    pb = bubble_point(c)
    q_aof = ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    lin, geo, hot = replace(c, t_model=0), replace(c, t_model=2), replace(c, t_model=1)
    v_lin, v_geo, v_hot = _temp_state(lin, pb), _temp_state(geo, pb), _temp_state(hot, pb)
    esp = c.lift == 'esp'

    def t_wh_at(cc: Case, q: float, p_wf: float | None = None):
        """Температура на устье при дебите q по расчетной модели; None, если поток до устья не доходит."""
        try:
            if esp:
                up = esp_chain_up(cc, q, ipr_pwf(q, cc.p_res, pb, cc.pi, cc.fw) if p_wf is None else p_wf)
                return (None, None) if (up is None or up['p_wh'] <= P_MIN) else (float(up['t_wh']), float(up['t_int']))
            if p_wf is None:
                return float(nat_heat(cc, q)['t_wh']), None
            p, tt = pipe_up_heat(make_feed(cc, q), cc.h_perf, cc.d_tub, p_wf, t_inflow(cc, q, pb), cc.corr, heat_env(cc))
            return (float(tt.top) if p > P_MIN else None), None
        except Exception:
            return None, None

    qs = [float(v) for v in np.linspace(0.03, 0.97, n) * q_aof]
    if v_hot['ok']:
        qs = sorted(qs + [v_hot['q']])
    pts = [t_wh_at(hot, q) for q in qs]
    by_q = {'q': qs, 't_wh': [a for a, _ in pts], 't_int': [b for _, b in pts] if esp else None}

    warm = None
    if v_hot['ok']:
        days = sorted(set(WARM_DAYS) | {float(c.t_days)})
        days = [d for d in days if d <= max(90.0, c.t_days)]
        warm = {'days': days, 't_wh': [t_wh_at(replace(hot, t_days=d), v_hot['q'], v_hot['p_wf'])[0] for d in days]}

    # длина релаксации: через сколько метров разница температур потока и породы падает в e раз
    relax = None
    ref = v_hot if v_hot['ok'] else None
    if ref:
        f = make_feed(c, ref['q'])
        f.calc(max(ref['p_wf'] * 0.5, 5.0), 0.5 * (c.t_res + ref['t_wh']))
        w, cp = _mass_rate(f), float(f.cmix_JkgC())
        env = heat_env(hot, c.h_pump if esp else None, 0.0)
        k = lambda u: 1.0 / (2.0 * math.pi / (cp * w) * (u * env.k_form / (env.k_form + u * env.td)))  # noqa: E731
        relax = {'gas': k(env.u_gas), 'liq': k(env.u_liq), 'cas': k(env.u_cas), 'w': w, 'cp': cp}
    env0 = heat_env(hot, c.h_pump if esp else None, 0.0)
    res = {
        'mode': 'temp', 'case': c.to_dict(), 'lift': c.lift, 'fluid': fluid_summary(c), 'q_aof': q_aof, 'pb': pb,
        'model': c.t_model, 'variants': [v_lin, v_geo, v_hot], 'op': {0: v_lin, 1: v_hot, 2: v_geo}[c.t_model],
        'heat': {'u_cas': env0.u_cas, 'u_liq': env0.u_liq, 'u_gas': env0.u_gas, 'td': env0.td,
                 'a_form': c.k_form / (c.rho_form * c.c_form)},
        'rock': {'h': [0.0, c.h_perf], 't': [c.t_amb, c.t_res]}, 'by_q': by_q, 'warm': warm, 'relax': relax,
        'h_pump': c.h_pump if esp else None,
    }
    res['messages'] = _messages_temp(c, res)
    return res


def _jt_txt(c: Case, hot: dict) -> str:
    """Начало фразы про путь тепла: что происходит с температурой в пласте."""
    d = hot['t_wf'] - c.t_res
    if abs(d) < 0.05:
        return 'в пласте температура флюида не меняется, '
    return (f'на пути по пласту (депрессия {c.p_res - hot["p_wf"]:.0f} атм) поток {"греется" if d > 0 else "остывает"} на {_ru(abs(d), 1)} °C '
            f'(эффект Джоуля-Томсона: {"жидкость при падении давления греется" if d > 0 else "свободный газ при расширении охлаждается"}), ')


def _messages_temp(c: Case, r: dict) -> list:
    m = []
    lin, geo, hot = r['variants']
    esp = c.lift == 'esp'
    ht = r.get('heat')
    cur, oth = (hot, lin) if c.t_model == 1 else ((geo, hot) if c.t_model == 2 else (lin, hot))
    if not hot['ok'] and not lin['ok']:
        m.append({'level': 'warn', 'text': 'Рабочей точки нет ни по одной модели температуры: ' + ('насос не поднимает жидкость до устья.' if esp else 'скважина не фонтанирует.')
                  + ' График «от дебита» показывает, какой была бы температура на устье.'})
    elif c.t_model == 2:
        if esp and geo['ok']:
            txt = (f'Сейчас стенд считает по геотерме: ниже насоса температура флюида равна температуре породы, выше насоса '
                   f'к ней прибавлен нагрев в насосе ({_ru(geo["t_dis"] - geo["t_int"])} °C). На устье {geo["t_wh"]:.0f} °C при температуре породы '
                   f'у поверхности {c.t_amb:.0f} °C. Допущение: теплообмена с породой нет, нагрев в насосе до устья не рассеивается.')
        else:
            txt = (f'Сейчас стенд считает по геотерме: температура флюида на каждой глубине равна температуре породы, на устье {c.t_amb:.0f} °C. '
                   'Это предел при дебите, стремящемся к нулю: длина релаксации много меньше глубины скважины.')
        if hot['ok'] and geo['ok']:
            txt += (f' По расчету теплообмена на устье было бы {hot["t_wh"]:.0f} °C, а дебит {_ru(hot["q"])} м³/сут вместо {_ru(geo["q"])}.')
        m.append({'level': 'info', 'text': txt})
    elif c.t_model == 0:
        txt = (f'Сейчас стенд считает по линейной модели: на устье заданы {c.t_wh_set:.0f} °C, между устьем и пластом прямая. '
               'Это допущение: температура устья от дебита не зависит.')
        if esp and lin['ok'] and lin.get('t_dis') is not None and lin.get('t_int') is not None:
            txt += (f' Выше насоса к прямой прибавлен нагрев в насосе ({_ru(lin["t_dis"] - lin["t_int"])} °C), '
                    f'поэтому на устье {lin["t_wh"]:.0f} °C.')
        if hot['ok'] and lin['ok']:
            txt += (f' По расчету теплообмена на устье было бы {hot["t_wh"]:.0f} °C, а дебит {_ru(hot["q"])} м³/сут вместо {_ru(lin["q"])}.'
                    ' Переключите модель, чтобы расчет пошел по всему стенду.')
        elif hot['ok']:
            txt += f' По расчету теплообмена скважина работала бы: {_ru(hot["q"])} м³/сут, на устье {hot["t_wh"]:.0f} °C.'
        m.append({'level': 'info', 'text': txt})
    else:
        txt = (f'Температура флюида считается по теплообмену с породой. Порода у поверхности {c.t_amb:.0f} °C, пласт {c.t_res:.0f} °C, '
               f'скважина работает {str(round(c.t_days, 1)).rstrip("0").rstrip(".").replace(".", DEC)} сут.')
        if hot['ok']:
            txt += f' На устье получилось {hot["t_wh"]:.0f} °C.'
            if lin['ok']:
                dq = hot['q'] - lin['q']
                txt += (f' С линейной моделью ({lin["t_wh"]:.0f} °C на устье) дебит был бы {_ru(lin["q"])} м³/сут: '
                        + ('практически тот же.' if abs(dq) < 0.25 else f'разница {"+" if dq >= 0 else "−"}{_ru(abs(dq))} м³/сут.'))
        m.append({'level': 'ok', 'text': txt})
    if hot['ok']:
        if esp:
            m.append({'level': 'info', 'text': f'По расчету: {_jt_txt(c, hot)}от забоя до приема остывает на {_ru(hot["t_wf"] - hot["t_int"], 1)} °C, в насосе греется на '
                      f'{_ru(hot["t_dis"] - hot["t_int"], 1)} °C (потери насоса уходят в жидкость), по НКТ до устья теряет {_ru(hot["t_dis"] - hot["t_wh"], 1)} °C.'})
            lev = hot.get('h_lev')
            if lev is not None:
                if lev <= 1.0:
                    zt = 'Затруб залит жидкостью до устья: она проводит тепло к колонне, НКТ остывает быстро.'
                elif lev >= c.h_pump - 1.0:
                    zt = 'Уровень отжат до приема: вся НКТ окружена газом, он работает как теплоизоляция.'
                else:
                    zt = (f'Выше уровня ({lev:.0f} м) НКТ окружена газом, он изолирует; ниже уровня в затрубе жидкость, там поток остывает быстрее. '
                          'На графике в этом месте излом.')
                m.append({'level': 'info', 'text': zt + ' Уровень берется с вкладки «Затруб».'})
        else:
            m.append({'level': 'info', 'text': f'По расчету: {_jt_txt(c, hot)}от забоя до устья теряет {_ru(hot["t_wf"] - hot["t_wh"], 1)} °C. '
                      'Затруб фонтанной скважины считается заполненным газом: он изолирует НКТ.'})
    rx = r.get('relax')
    if rx:
        m.append({'level': 'info', 'text': f'Длина релаксации (на ней разница температур флюида и породы падает в 2.7 раза) при этом дебите: '
                  f'{rx["gas"]:.0f} м, если в затрубе газ, и {rx["liq"]:.0f} м, если жидкость. Она пропорциональна массовому расходу '
                  f'({_ru(rx["w"], 2)} кг/с): больше дебит, горячее устье.'})
    bq = r['by_q']
    vals = [v for v in bq['t_wh'] if v is not None]
    if len(vals) >= 2:
        m.append({'level': 'info', 'text': ('В диапазоне дебитов на графике' if c.t_model == 1 else 'По расчетной модели в диапазоне дебитов скважины')
                  + f' температура на устье меняется от {min(vals):.0f} до {max(vals):.0f} °C. '
                  'По ней на практике оценивают дебит и замечают остановку скважины.'})
    if c.pvt_corr == 1 and hot['ok'] and hot['t_wh'] < T_MCCAIN_MIN:
        m.append({'level': 'info', 'text': f'Набор Маккейна не считается ниже {T_MCCAIN_MIN:.0f} °C: у устья свойства флюида взяты как при {T_MCCAIN_MIN:.0f} °C.'})
    m.append({'level': 'info', 'text': 'Модель Хасана-Кабира из Unifloc VBA (класс CAmbientFormation): теплопроводность пород, цемента и труб и теплоотдача в затрубе '
              'взяты по умолчанию Unifloc. Радиусы труб взяты из конструкции скважины (в Unifloc они в расчет не передаются). '
              'Изменение температуры в пласте на депрессии считается как в классе пласта Unifloc (calc_t_fluid_C). Нагрев от ПЭД не учитывается, как и в Unifloc.'
              + (f' Коэффициенты теплопередачи U: ниже насоса {_ru(ht["u_cas"])}, НКТ в жидкости {_ru(ht["u_liq"])}, НКТ в газе {_ru(ht["u_gas"], 2)} Вт/м²/°C; '
                 f'температуропроводность породы {_ru(ht["a_form"] * 1e6, 2)}·10⁻⁶ м²/с.' if ht else '')})
    if c.t_model == 1:
        m.append({'level': 'info', 'text': 'Поле «Температура на устье» в расчетной модели на скважину не влияет: устье получается из расчета.'})
    return m


# --------------------------------------------------------------------------------------
# Вкладка «Флюид», вид «По пути системы»: свойства потока в узлах скважины
# --------------------------------------------------------------------------------------
def _path_state(c: Case, f: Feed, p: float, t: float, flow: bool) -> dict:
    """Свойства потока f при давлении p и температуре t. flow=False: расходов нет (скважина не работает)."""
    f.calc(p, t_pvt(c, t))
    d = {'p': float(p), 't': float(t), 'rp': float(f.rp_m3m3), 'pb': float(f.pb_calc_atma), 'rs': float(f.rs_m3m3), 'bo': float(f.b_oil_m3m3),
         'gas': float(f.gas_fraction_d), 'rho': float(f.rho_mix_rc_kgm3), 'mu_o': float(f.mu_oil_cP), 'mu_l': float(f.mu_liq_cP),
         'q_mix': float(f.q_mix_rcm3day) if flow else None, 'q_gas': float(f.q_gas_rcm3day) if flow else None}
    d['rs'] = min(d['rs'], d['rp'])  # растворено не больше, чем есть в потоке
    return d


def calc_path(c: Case) -> dict:
    """Свойства флюида в узлах: пласт, забой, прием, вход в насос, выкид, устье, за штуцером.

    Состав потока меняется в одном месте: на приеме насоса часть свободного газа уходит в затруб. Насос, трубы и штуцер
    меняют только давление и температуру. На фонтане состав один от пласта до устья.
    """
    pb = bubble_point(c)
    esp = c.lift == 'esp'
    r = solve_esp(c, pb) if esp else solve_natural(c, pb)
    res = {'mode': 'path', 'lift': c.lift, 'case': c.to_dict(), 'fluid': fluid_summary(c), 'ok': r is not None, 'q': r['q'] if r else None,
           'points': [], 'sep': None, 't_calc': c.t_model == 1, 't_clamped': False}
    pts = res['points']
    f0 = make_feed(c, r['q'] if r else 1.0)

    def add(pid, name, f, p, t, feed, step=None, sub=None):
        d = _path_state(c, f, p, t, r is not None)
        d.update(id=pid, name=name, feed=feed, step=step, sub=sub)
        if feed == 1:  # для графика «без сепарации»: те же давление и температура, но пластовый флюид
            ns = _path_state(c, f0.clone(), p, t, True)
            d['nosep'] = {k: ns[k] for k in ('rp', 'pb', 'rs', 'gas', 'rho', 'mu_o', 'q_mix')}
        if c.pvt_corr == 1 and t < T_MCCAIN_MIN:
            res['t_clamped'] = True
        pts.append(d)
        return d

    add('res', 'Пласт', f0.clone(), c.p_res, c.t_res, 0, sub='вдали от скважины')
    m = []
    if r is None:
        m.append({'level': 'warn', 'text': ('С этим насосом' if esp else 'На фонтане') + ' рабочей точки нет: скважина не работает, поэтому показан только флюид '
                  'в пласте. Поменяйте параметры или переключите способ эксплуатации.'})
        res['messages'] = m
        return res
    q, p_wf = r['q'], r['p_wf']
    t_wf = r.get('t_wf', c.t_res)
    dt_wf = t_wf - c.t_res
    add('wf', 'Забой', f0.clone(), p_wf, t_wf, 0, sub=f'{c.h_perf:.0f} м',
        step=f'приток: депрессия {_ru(c.p_res - p_wf, 0)} атм' + (f', {"нагрев" if dt_wf > 0 else "охлаждение"} {_ru(abs(dt_wf))} °C' if abs(dt_wf) >= 0.05 else ''))
    if esp:
        up = r if '_feed_pump' in r else esp_chain_up(c, q, p_wf)
        sp = up['sep']
        f1 = up['_feed_pump']
        a = add('int', 'Прием, до сепарации', f0.clone(), up['p_int'], up['t_int'], 0, sub=f'{c.h_pump:.0f} м',
                step=f'колонна под насосом, {_ru(c.h_perf - c.h_pump, 0)} м')
        b = add('pin', 'Вход в насос', f1.clone(), up['p_int'], up['t_int'], 1, sub='после сепарации',
                step=f'сепарация: в затруб уходит {_ru(sp["k_tot"] * 100, 0)}% свободного газа')
        d = add('dis', 'Выкид насоса', f1.clone(), up['p_dis'], up['t_dis'], 1,
                step=f'насос: +{_ru(up["p_dis"] - up["p_int"], 0)} атм, +{_ru(up["t_dis"] - up["t_int"])} °C')
        w = add('wh', 'Устье', f1.clone(), up['p_wh'], up['t_wh'], 1, sub='перед штуцером' if c.choke_d > 0 else None, step=f'НКТ, {_ru(c.h_pump, 0)} м')
        res['sep'] = {'k_tot': sp['k_tot'], 'k_nat': sp['k_nat'], 'k_gs': sp['k_gs'], 'rp0': a['rp'], 'rp1': b['rp'], 'pb0': a['pb'], 'pb1': b['pb'],
                      'gas0': a['gas'], 'gas1': b['gas'], 'q0': a['q_mix'], 'q1': b['q_mix'], 'q_gas_ann': (a['q_gas'] or 0.0) - (b['q_gas'] or 0.0)}
        b['was'] = {'rp': a['rp'], 'pb': a['pb'], 'gas': a['gas'], 'rho': a['rho'], 'q_mix': a['q_mix']}
        f_top, p_top, t_top = f1, up['p_wh'], up['t_wh']
        if sp['k_tot'] > 0.005 and a['gas'] > 0.005:
            m.append({'level': 'info', 'text': f'Состав потока меняется в одном месте, на приеме насоса: в затруб уходит {_ru(sp["k_tot"] * 100, 0)}% свободного газа. '
                      f'Газовый фактор потока падает с {_ru(a["rp"], 0)} до {_ru(b["rp"], 0)} м³/м³, давление насыщения с {_ru(a["pb"], 0)} до {_ru(b["pb"], 0)} атм. '
                      'Выше насоса по НКТ идет уже этот флюид, а не пластовый.'})
        else:
            m.append({'level': 'info', 'text': 'На приеме свободного газа нет или он весь идет в насос: состав потока не меняется, выше насоса течет тот же флюид, что в пласте.'})
        if d['gas'] < 0.0005:
            m.append({'level': 'info', 'text': f'На выкиде {_ru(d["p"], 0)} атм: это выше давления насыщения нового флюида ({_ru(d["pb"], 0)} атм), весь газ снова растворен. '
                      'Насос состав не меняет, он только поднимает давление и немного греет поток.'})
        else:
            m.append({'level': 'info', 'text': f'На выкиде {_ru(d["p"], 0)} атм, это ниже давления насыщения нового флюида ({_ru(d["pb"], 0)} атм): '
                      f'свободного газа остается {_ru(d["gas"] * 100, 0)}% по объему. Насос состав не меняет, он только поднимает давление и немного греет поток.'})
    else:
        t_wh = r['t_wh']
        w = add('wh', 'Устье', f0.clone(), wh_pressure(c, q, t_wh=t_wh), t_wh, 0, sub='перед штуцером' if c.choke_d > 0 else None, step=f'НКТ, {_ru(c.h_perf, 0)} м')
        f_top, p_top, t_top = f0, w['p'], t_wh
        m.append({'level': 'info', 'text': 'На фонтане состав потока не меняется: от пласта до устья течет один и тот же флюид, меняются только давление и температура. '
                  'С насосом часть газа на приеме уходит в затруб: переключите «С ЭЦН» и сравните.'})
    if c.choke_d > 0 and c.p_line < p_top - 0.05:
        add('line', 'За штуцером', f_top.clone(), c.p_line, t_top, pts[-1]['feed'], sub='в линии', step=f'штуцер {c.choke_d:g} мм: −{_ru(p_top - c.p_line, 0)} атм')
        m.append({'level': 'info', 'text': 'Температура за штуцером принята такой же, как перед ним: охлаждение газа на штуцере стенд не считает.'})
    hot = max(pts[1:], key=lambda x: x['mu_o'])
    cold_ratio = hot['mu_o'] / max(pts[1]['mu_o'], 1e-9)
    if cold_ratio >= 2.0:
        m.append({'level': 'info', 'text': f'Самая вязкая нефть в точке «{hot["name"].lower()}»: {_ru(hot["mu_o"], 1 if hot["mu_o"] < 100 else 0)} сП против {_ru(pts[1]["mu_o"], 1)} сП на забое. '
                  f'Причины две: поток остыл до {_ru(hot["t"], 0)} °C и из нефти вышел газ.'})
    if res['t_clamped']:
        m.append({'level': 'info', 'text': f'Набор Маккейна ниже {T_MCCAIN_MIN:.0f} °C не работает: в холодных точках свойства взяты как при {T_MCCAIN_MIN:.0f} °C.'})
    res['messages'] = m
    return res


def calc(c: Case) -> dict:
    """Полный расчет для интерфейса."""
    res = calc_esp(c) if c.lift == 'esp' else calc_natural(c)
    res['fluid'] = fluid_summary(c)
    res['wellhead'] = wellhead_info(c, res)
    if c.choke_d > 0 and res.get('op'):
        w = res['wellhead']
        res['messages'].append({'level': 'info', 'text': f'Штуцер {c.choke_d:g} мм: давление на устье не задано, а считается. '
                                f'При этом дебите перед штуцером {w["p_wh"]:.1f} атм, за ним {c.p_line:.0f} атм'
                                + (', истечение критическое.' if w['critical'] else '.')})
    t_low = (res['op'] or {}).get('t_wh', c.t_amb) if c.t_model == 1 else c.t_wh_set
    if c.pvt_corr == 1 and t_low < T_MCCAIN_MIN:
        res['messages'].append({'level': 'info', 'text': f'Набор Маккейна не считается ниже {T_MCCAIN_MIN:.0f} °C: в верхней части ствола '
                                                          f'свойства флюида взяты как при {T_MCCAIN_MIN:.0f} °C.'})
    return res


def warmup() -> None:
    """Первый вызов компилирует ядро unfpy (numba). Делаем это один раз при старте."""
    up_flag()
    for corr in CORRELATIONS:
        calc_natural(Case(corr=corr), n=6, with_profile=True)
    calc_esp(Case(lift='esp', p_res=200, fw=50, gas_sep=1), n=6)
    for k in PVT_SETS:
        calc_pvt(Case(pvt_corr=k), n=8)
    calc_bench(Case(lift='esp', p_res=200, fw=50), n=4)
    calc_sep(Case(lift='esp', p_res=200, fw=50, gas_sep=1), pkv=0.3, n=4)
