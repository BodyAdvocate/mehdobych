"""PipeTrajectory class — measured depth vs vertical depth and diameters."""

import numpy as np

from unfpy.core.interpolation import Interpolation


class PipeTrajectory:
    """Well trajectory: measured depth -> vertical depth, angle, diameter."""

    def __init__(self) -> None:
        """Initialize empty vertical trajectory with default roughness."""
        self._h_abs = Interpolation('h_mes_m', 'h_vert_m')
        self._angle = Interpolation('h_mes_m', 'angle_deg', is_step=True)
        self._diam = Interpolation('h_mes_m', 'd_m', is_step=True)
        self.wall_roughness_m: float = 0.0001
        self.wall_thickness_mm: float = 10.0

    def init_from_curves(self, h_abs_curve: Interpolation, diam_curve_mm: Interpolation) -> None:
        """
        Инициализация из кривых h_abs(h_mes) и diam(h_mes).

        :param h_abs_curve: Кривая MD -> TVD. Type: Interpolation
        :param diam_curve_mm: Кривая MD -> диаметр в мм. Type: Interpolation
        :return: None
        """
        self._h_abs = h_abs_curve
        self._diam = diam_curve_mm.transform(mult_y=0.001)
        self._diam.is_step = True

        x = h_abs_curve.x
        y = h_abs_curve.y
        if len(x) < 2:
            self._angle = Interpolation('h_mes_m', 'angle_deg', is_step=True)
            return

        dx = np.diff(x)
        dy = np.diff(y)
        valid = dx > 0
        # sin(angle) = dTVD/dMD
        sina = np.clip(dy[valid] / dx[valid], -1.0, 1.0)
        angles = np.degrees(np.arcsin(sina))

        seg_x = x[:-1][valid]
        angle_x = np.append(seg_x, x[-1])
        angle_y = np.append(angles, angles[-1])

        self._angle = Interpolation('h_mes_m', 'angle_deg', is_step=True)
        self._angle._set_sorted_arrays(angle_x, angle_y)

    def init_vertical(self, length_m: float, diam_mm: float) -> None:
        """
        Initialize as simple vertical pipe.

        :param length_m: Pipe length, m. Type: float
        :param diam_mm: Inner diameter, mm. Type: float
        :return: None
        """
        self._h_abs = Interpolation.from_arrays(np.array([0.0, length_m]), np.array([0.0, length_m]))
        self._diam = Interpolation('h_mes_m', 'd_m', is_step=True)
        self._diam.add_point(0.0, diam_mm * 0.001)
        self._diam.add_point(length_m, diam_mm * 0.001)
        self._angle = Interpolation('h_mes_m', 'angle_deg', is_step=True)
        # 90 deg = vertical (from horizontal)
        self._angle.add_point(0.0, 90.0)
        self._angle.add_point(length_m, 90.0)

    @property
    def length_m(self) -> float:
        """
        Total measured depth (pipe length).

        :return: Length in m. Type: float
        """
        return self._h_abs.max_x - self._h_abs.min_x

    @property
    def depth_m(self) -> float:
        """
        Total vertical depth change.

        :return: Vertical depth in m. Type: float
        """
        return self._h_abs.get_point(self._h_abs.max_x) - self._h_abs.get_point(self._h_abs.min_x)

    def h_abs_m(self, h_mes_m: float) -> float:
        """
        Vertical depth at measured depth.

        :param h_mes_m: Measured depth, m. Type: float
        :return: Vertical depth, m. Type: float
        """
        return self._h_abs.get_point(h_mes_m)

    def angle_deg(self, h_mes_m: float) -> float:
        """
        Inclination angle from horizontal at measured depth.

        :param h_mes_m: Measured depth, m. Type: float
        :return: Angle in degrees. Type: float
        """
        return self._angle.get_point(h_mes_m)

    def diam_m(self, h_mes_m: float) -> float:
        """
        Inner diameter at measured depth.

        :param h_mes_m: Measured depth, m. Type: float
        :return: Diameter in m. Type: float
        """
        return self._diam.get_point(h_mes_m)

    def h_abs_array(self, h_mes: np.ndarray) -> np.ndarray:
        """
        Массив вертикальных глубин для массива измеренных глубин.

        :param h_mes: Массив MD, м. Type: np.ndarray
        :return: Массив TVD, м. Type: np.ndarray
        """
        return self._h_abs.get_points(h_mes)

    def angle_array(self, h_mes: np.ndarray) -> np.ndarray:
        """
        Массив углов наклона для массива измеренных глубин.

        :param h_mes: Массив MD, м. Type: np.ndarray
        :return: Массив углов, градусы. Type: np.ndarray
        """
        return self._angle.get_points(h_mes)

    def diam_array(self, h_mes: np.ndarray) -> np.ndarray:
        """
        Массив диаметров для массива измеренных глубин.

        :param h_mes: Массив MD, м. Type: np.ndarray
        :return: Массив диаметров, м. Type: np.ndarray
        """
        return self._diam.get_points(h_mes)

    def discretize(self, step_m: float = 100.0) -> dict[str, np.ndarray]:
        """
        Дискретизация траектории в массив точек с заданным шагом.

        Аналог VBA calc_trajectory(). Точки смены диаметра включаются в сетку.

        :param step_m: Шаг дискретизации, м. Type: float
        :return: Словарь массивов: h_mes_m, h_abs_m, angle_deg, diam_m. Type: dict
        :rtype: dict
        """
        md_min = self._h_abs.min_x
        md_max = self._h_abs.max_x

        grid = np.arange(md_min, md_max + step_m * 0.5, step_m)
        if grid[-1] < md_max:
            grid = np.append(grid, md_max)

        # construction points — точки смены диаметра
        constr = self._diam.x
        grid = np.union1d(grid, constr[(constr >= md_min) & (constr <= md_max)])

        return {
            'h_mes_m': grid,
            'h_abs_m': self._h_abs.get_points(grid),
            'angle_deg': self._angle.get_points(grid),
            'diam_m': self._diam.get_points(grid),
        }

    @property
    def roughness_m(self) -> float:
        """
        Wall roughness in meters.

        :return: Roughness, m. Type: float
        """
        return self.wall_roughness_m
