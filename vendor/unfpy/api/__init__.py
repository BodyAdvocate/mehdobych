"""unfpy API — плоские пользовательские функции для расчётов.

Один импорт — доступ ко всем расчётным функциям::

    from unfpy.api import pvt_rs_m3m3, encode_feed, encode_esp_pump

Функции организованы по префиксам:

- ``pvt_`` — расчёт PVT-свойств флюидов (rs, bo, mu, pb, z, rho, gas_fraction,
  compressibility, salinity, surface_tension, heat_capacity, viscosity)
- ``feed_`` — расчёт свойств потока (gas_fraction, rho, mu, q, m, fm, mod_*, ...)
- ``encode_feed`` — кодирование параметров флюида в JSON
- ``pipe_`` — расчёт трубопровода (давление, градиент)
- ``encode_pipe_*`` — кодирование параметров трубы (конструкция, траектория, объект)
- ``ipr_`` — расчёт IPR по методу Фогеля (дебит, давление, PI, кривая)
- ``encode_ipr`` — кодирование параметров IPR в словарь
- ``choke_`` — расчёт штуцера (давление, дебит, диаметр, калибровка)
- ``encode_choke`` — кодирование параметров штуцера в словарь
- ``crv_`` — работа с интерполяционными кривыми (интерполяция, обратная задача, пересечение)
- ``esp_`` — расчёт электроцентробежных насосов, двигателей и газосепараторов
- ``encode_esp_*`` — кодирование параметров ЭЦН, двигателя, кабеля, газосепаратора в словари

API-функции могут принимать на вход:

- числа (float, np.ndarray)
- строки JSON с параметрами флюида
- объекты PVT
- словари параметров оборудования

Возвращают float, np.ndarray, JSON-строку или dict.
"""

from unfpy.api.choke import (
    choke_calibr,
    choke_d_from_dp_mm,
    choke_p_atma,
    choke_pin_from_pout_atma,
    choke_pout_from_pin_atma,
    choke_q_from_dp_sm3day,
    choke_q_sm3day,
    encode_choke,
)
from unfpy.api.curve import (
    crv_interpolation,
    crv_intersection,
    crv_solve,
)
from unfpy.api.esp import (
    encode_esp_cable,
    encode_esp_motor,
    encode_esp_pump,
    encode_esp_separation,
    esp_calc_stages_num,
    esp_eff_fr,
    esp_gassep_ksep_d,
    esp_gassep_name,
    esp_head_m,
    esp_id_by_rate,
    esp_motor_calc_mom,
    esp_motor_calc_slip,
    esp_motor_nameplate,
    esp_name,
    esp_opt_rate_m3day,
    esp_p_atma,
    esp_power_w,
    esp_rate_max_sm3day,
    esp_system_calc,
)
from unfpy.api.ipr import (
    encode_ipr,
    ipr_crv,
    ipr_pi_sm3dayatm,
    ipr_pwf_atma,
    ipr_q_liq_sm3day,
)
from unfpy.api.pipe import (
    encode_pipe,
    encode_pipe_construction,
    encode_pipe_object,
    encode_pipe_trajectory,
    pipe_dpdl_atmm,
    pipe_p_atma,
)
from unfpy.api.pvt import (
    encode_feed,
    feed_calc,
    feed_cjt_katm,
    feed_cliq_jkgc,
    feed_fm_gas_fr,
    feed_fm_oil_fr,
    feed_fm_wat_fr,
    feed_gas_fraction_d,
    feed_gas_fraction_with_sep,
    feed_m_gas_kgsec,
    feed_m_oil_kgsec,
    feed_m_wat_kgsec,
    feed_mod_after_separation,
    feed_mod_after_separation_json,
    feed_mod_mix_json,
    feed_mod_split,
    feed_mod_split_json,
    feed_mod_split_main_json,
    feed_mu_liq_cp,
    feed_mu_mix_cp,
    feed_p_gas_fraction_atma,
    feed_q_gas_free_sm3day,
    feed_q_gas_rcm3day,
    feed_q_liq_rcm3day,
    feed_q_mix_rcm3day,
    feed_rho_liq_kgm3,
    feed_rho_mix_kgm3,
    feed_rp_gas_fraction_m3m3,
    feed_st_liqgas_Nm,
    pvt_b_gas_m3m3,
    pvt_b_oil_m3m3,
    pvt_b_wat_m3m3,
    pvt_compressibility_gas_1atm,
    pvt_compressibility_oil_1atm,
    pvt_compressibility_wat_1atm,
    pvt_cp_gas_jkgc,
    pvt_cp_liq_jkgc,
    pvt_cp_oil_jkgc,
    pvt_cp_wat_jkgc,
    pvt_cv_gas_jkgc,
    pvt_mu_deadoil_cp,
    pvt_mu_gas_cP,
    pvt_mu_liq_cp,
    pvt_mu_oil_cP,
    pvt_mu_wat_cP,
    pvt_pb_atma,
    pvt_rho_gas_kgm3,
    pvt_rho_oil_kgm3,
    pvt_rho_wat_kgm3,
    pvt_rs_at_pb_m3m3,
    pvt_rs_m3m3,
    pvt_rsb_m3m3,
    pvt_salinity_ppm,
    pvt_st_oilgas_Nm,
    pvt_st_watgas_Nm,
    pvt_z,
)
