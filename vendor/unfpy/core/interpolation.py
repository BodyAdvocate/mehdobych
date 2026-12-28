"""Интерполяция кривых — универсальный класс Interpolation.

Класс ``Interpolation`` хранит упорядоченный набор точек (x, y) и поддерживает:
- линейную / ступенчатую интерполяцию и экстраполяцию
- сплайн-интерполяцию (cubic, akima, linear через scipy)
- обратную задачу (поиск x по y) — для линейных и сплайн-кривых
- векторные операции: transform, subtract, intersection

Все вычисления выполняются через единый метод :meth:`eval`, который
автоматически выбирает линейную или сплайн-интерполяцию.
"""

from __future__ import annotations

import copy

import numpy as np
from scipy.interpolate import Akima1DInterpolator, CubicSpline, interp1d
from scipy.optimize import brentq

_SPLINE_METHODS = frozenset({'linear', 'cubic', 'akima'})


class Interpolation:
    """
    1-D интерполяционная кривая y=f(x) с упорядоченным хранением точек.

    Поддерживает линейную/ступенчатую интерполяцию, сплайны (cubic, akima),
    обратный поиск (solve) и векторные операции над кривыми.
    """

    def __init__(
        self,
        x_name: str = 'x',
        y_name: str = 'y',
        is_step: bool = False,
    ) -> None:
        """
        Инициализация пустой интерполяционной кривой.

        :param x_name: Метка оси x. Type: str
        :param y_name: Метка оси y. Type: str
        :param is_step: Ступенчатый режим вместо линейного. Type: bool
        """
        self.x_name = x_name
        self.y_name = y_name
        self.is_step = is_step
        self._x: np.ndarray = np.empty(0, dtype=float)
        self._y: np.ndarray = np.empty(0, dtype=float)
        self._stable: np.ndarray = np.empty(0, dtype=bool)
        self._spline = None
        self._spline_method: str | None = None

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def num_points(self) -> int:
        """
        Количество сохранённых точек.

        :return: Количество точек. Type: int
        """
        return len(self._x)

    @property
    def x(self) -> np.ndarray:
        """
        Массив x-координат (отсортирован).

        :return: Массив значений x. Type: np.ndarray
        """
        return self._x

    @property
    def y(self) -> np.ndarray:
        """
        Массив y-координат.

        :return: Массив значений y. Type: np.ndarray
        """
        return self._y

    @property
    def min_x(self) -> float:
        """
        Минимальное значение x.

        :return: Минимальный x или 0 если кривая пустая. Type: float
        """
        return float(self._x[0]) if len(self._x) else 0.0

    @property
    def max_x(self) -> float:
        """
        Максимальное значение x.

        :return: Максимальный x или 0 если кривая пустая. Type: float
        """
        return float(self._x[-1]) if len(self._x) else 0.0

    @property
    def min_y(self) -> float:
        """
        Минимальное значение y.

        :return: Минимальный y или 0 если кривая пустая. Type: float
        """
        return float(self._y.min()) if len(self._y) else 0.0

    @property
    def max_y(self) -> float:
        """
        Максимальное значение y.

        :return: Максимальный y или 0 если кривая пустая. Type: float
        """
        return float(self._y.max()) if len(self._y) else 0.0

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def clear(self) -> None:
        """
        Сбросить все данные и инвалидировать кэш сплайна.

        :return: None
        """
        self._x = np.empty(0, dtype=float)
        self._y = np.empty(0, dtype=float)
        self._stable = np.empty(0, dtype=bool)
        self._spline = None
        self._spline_method = None

    def add_point(self, x: float, y: float, stable: bool = False) -> None:
        """
        Добавить или обновить точку, сохраняя сортировку по x.

        :param x: Координата x. Type: float
        :param y: Координата y. Type: float
        :param stable: Пометить как стабильную (опорную) точку. Type: bool
        :return: None
        """
        idx = np.searchsorted(self._x, x)
        if idx < len(self._x) and self._x[idx] == x:
            self._y[idx] = y
            self._stable[idx] = stable
            self._spline = None
            self._spline_method = None
            return
        self._x = np.insert(self._x, idx, x)
        self._y = np.insert(self._y, idx, y)
        self._stable = np.insert(self._stable, idx, stable)
        self._spline = None
        self._spline_method = None

    def _set_sorted_arrays(self, x: np.ndarray, y: np.ndarray) -> None:
        """
        Установить x/y массивы напрямую (должны быть отсортированы по x).

        :param x: Отсортированный массив x. Type: np.ndarray
        :param y: Соответствующий массив y. Type: np.ndarray
        :raises ValueError: Если длины массивов не совпадают
        """
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        if len(x) != len(y):
            raise ValueError(f'Array lengths differ: {len(x)} vs {len(y)}')
        self._x = x
        self._y = y
        self._stable = np.zeros(len(x), dtype=bool)
        self._spline = None
        self._spline_method = None

    # ------------------------------------------------------------------
    # Spline management
    # ------------------------------------------------------------------

    def _build_spline(self, method: str):
        """
        Создать scipy-интерполятор указанного метода.

        :param method: Метод интерполяции: 'linear', 'cubic', 'akima'. Type: str
        :return: Объект scipy-интерполятора
        :raises ValueError: Если недостаточно точек или метод неизвестен
        """
        n = self.num_points
        method = method.lower()
        if method == 'linear':
            if n < 2:
                raise ValueError('Need >=2 points for linear spline')
            return interp1d(self._x, self._y, kind='linear', fill_value='extrapolate'), method
        elif method == 'cubic':
            if n < 3:
                raise ValueError('Need >=3 points for cubic spline')
            return CubicSpline(self._x, self._y, extrapolate=True), method
        elif method == 'akima':
            if n < 5:
                raise ValueError('Need >=5 points for Akima spline')
            return Akima1DInterpolator(self._x, self._y), method
        else:
            raise ValueError(f'Unknown method: {method}')

    def init_interpolation(self, method: str = 'linear') -> None:
        """
        Построить и закэшировать сплайн-интерполятор.

        :param method: Один из 'linear', 'cubic', 'akima'. Type: str
        :return: None
        :raises ValueError: Если недостаточно точек для выбранного метода
        """
        self._spline, self._spline_method = self._build_spline(method)

    def _ensure_spline(self, method: str | None):
        """
        Получить сплайн: из кэша или создать новый.

        :param method: Метод или None для использования кэша. Type: Union[str, None]
        :return: Кортеж (spline, method_str)
        """
        if method is not None:
            method = method.lower()
            if self._spline is not None and self._spline_method == method:
                return self._spline, method
            spline, m = self._build_spline(method)
            self._spline = spline
            self._spline_method = m
            return spline, m
        if self._spline is not None:
            return self._spline, self._spline_method
        return None, None

    # ------------------------------------------------------------------
    # Unified evaluation
    # ------------------------------------------------------------------

    def eval(self, x, method: str | None = None):
        """
        Универсальная оценка кривой: линейная, ступенчатая или сплайн.

        Принимает скаляр (float) или массив (np.ndarray, list, Sequence).
        Возвращает float для скаляра, np.ndarray для массива.

        Если ``method`` задан ('linear', 'cubic', 'akima'), использует сплайн.
        Если ``method`` не задан и сплайн инициализирован — использует его.
        Иначе — линейная/ступенчатая интерполяция по точкам.

        :param x: Значение или массив значений x. Type: Union[float, np.ndarray]
        :param method: Метод интерполяции или None. Type: Union[str, None]
        :return: Интерполированное значение(я) y. Type: Union[float, np.ndarray]
        :raises ValueError: Если нет точек
        """
        scalar_input = np.ndim(x) == 0
        xs = np.atleast_1d(np.asarray(x, dtype=float))

        n = self.num_points
        if n == 0:
            raise ValueError('No points stored')
        if n == 1:
            result = np.full_like(xs, self._y[0])
            return float(result[0]) if scalar_input else result

        spline, _ = self._ensure_spline(method)
        if spline is not None:
            result = np.asarray(spline(xs), dtype=float)
            return float(result[0]) if scalar_input else result

        if self.is_step:
            idx = np.searchsorted(self._x, xs, side='right') - 1
            idx = np.clip(idx, 0, n - 1)
            result = self._y[idx].copy()
        else:
            result = self._eval_linear_with_extrap(xs)

        return float(result[0]) if scalar_input else result

    def _eval_linear_with_extrap(self, xs: np.ndarray) -> np.ndarray:
        """
        Линейная интерполяция с экстраполяцией за пределами диапазона.

        Внутри диапазона использует np.interp, за пределами — линейную
        экстраполяцию по первому/последнему сегменту.

        :param xs: Массив x-значений. Type: np.ndarray
        :return: Массив y-значений. Type: np.ndarray
        """
        result = np.interp(xs, self._x, self._y)

        if len(self._x) >= 2:
            dx = self._x[1] - self._x[0]
            if dx != 0:
                left = xs < self._x[0]
                if left.any():
                    slope = (self._y[1] - self._y[0]) / dx
                    result[left] = self._y[0] + slope * (xs[left] - self._x[0])

            dx = self._x[-1] - self._x[-2]
            if dx != 0:
                right = xs > self._x[-1]
                if right.any():
                    slope = (self._y[-1] - self._y[-2]) / dx
                    result[right] = self._y[-2] + slope * (xs[right] - self._x[-2])

        return result

    # ------------------------------------------------------------------
    # Unified solve (inverse interpolation)
    # ------------------------------------------------------------------

    def solve(
        self,
        y_value: float,
        method: str | None = None,
        extrapolate: bool = True,
        n_refine: int = 200,
    ) -> list[float]:
        """
        Найти все x, где кривая равна y_value (обратная интерполяция).

        Для линейных/ступенчатых кривых — векторный поиск по сегментам.
        Для сплайнов — brentq на детализированном представлении кривой.

        :param y_value: Целевое значение y. Type: float
        :param method: Метод интерполяции или None. Type: Union[str, None]
        :param extrapolate: Искать за пределами крайних точек. Type: bool
        :param n_refine: Число точек для детализации сплайна. Type: int
        :return: Отсортированный список решений x. Type: list[float]
        """
        n = self.num_points
        if n < 2:
            return []

        spline, _ = self._ensure_spline(method)

        if spline is not None:
            return self._solve_spline(spline, y_value, extrapolate, n_refine)

        return self._solve_linear(y_value, extrapolate)

    def _solve_linear(self, y_value: float, extrapolate: bool) -> list[float]:
        """
        Векторный поиск решений для линейной/ступенчатой кривой.

        :param y_value: Целевое значение y. Type: float
        :param extrapolate: Искать за пределами крайних точек. Type: bool
        :return: Отсортированный список x. Type: list[float]
        """
        x, y = self._x, self._y

        dy = np.diff(y)
        sign_change = ((y[:-1] <= y_value) & (y[1:] >= y_value)) | ((y[:-1] >= y_value) & (y[1:] <= y_value))

        solutions: list[float] = []

        crossing_mask = sign_change & (dy != 0)
        if crossing_mask.any():
            idx = np.where(crossing_mask)[0]
            xv = x[idx] + (x[idx + 1] - x[idx]) / dy[idx] * (y_value - y[idx])
            solutions.extend(xv.tolist())

        flat_mask = sign_change & (dy == 0)
        if flat_mask.any():
            idx = np.where(flat_mask)[0]
            solutions.extend(x[idx].tolist())

        if y[-1] == y_value:
            xv = float(x[-1])
            if xv not in solutions:
                solutions.append(xv)

        if not solutions and extrapolate:
            solutions.extend(self._extrapolate_solutions(y_value))

        return sorted(set(solutions))

    def _extrapolate_solutions(self, y_value: float) -> list[float]:
        """
        Экстраполяционный поиск решений за пределами кривой.

        :param y_value: Целевое значение y. Type: float
        :return: Список экстраполированных x. Type: list[float]
        """
        x, y = self._x, self._y
        results: list[float] = []

        y1, y2 = y[0], y[1]
        x1, x2 = x[0], x[1]
        if (y_value - y1) * (y1 - y2) > 0 and y1 != y2:
            results.append(float(x1 + (x2 - x1) / (y2 - y1) * (y_value - y1)))

        y1, y2 = y[-1], y[-2]
        x1, x2 = x[-1], x[-2]
        if (y_value - y1) * (y1 - y2) > 0 and y1 != y2:
            results.append(float(x1 + (x2 - x1) / (y2 - y1) * (y_value - y1)))

        return results

    def _solve_spline(
        self,
        spline,
        y_value: float,
        extrapolate: bool,
        n_refine: int,
    ) -> list[float]:
        """
        Поиск решений для сплайн-кривой через brentq на детализированной сетке.

        :param spline: Объект scipy-интерполятора
        :param y_value: Целевое значение y. Type: float
        :param extrapolate: Искать за пределами крайних точек. Type: bool
        :param n_refine: Число точек детализации. Type: int
        :return: Отсортированный список x. Type: list[float]
        """
        x_min, x_max = float(self._x[0]), float(self._x[-1])
        if extrapolate:
            span = x_max - x_min if x_max > x_min else 1.0
            x_min -= span * 0.5
            x_max += span * 0.5

        x_dense = np.linspace(x_min, x_max, n_refine)
        y_dense = np.asarray(spline(x_dense), dtype=float)
        dy = y_dense - y_value

        solutions: list[float] = []
        sign_change = (dy[:-1] * dy[1:]) < 0

        for i in np.where(sign_change)[0]:
            try:
                root = brentq(lambda xv: float(spline(xv)) - y_value, x_dense[i], x_dense[i + 1])
                solutions.append(float(root))
            except (ValueError, RuntimeError):
                pass

        exact_mask = np.abs(dy) < 1e-12
        if exact_mask.any():
            for xi in x_dense[exact_mask]:
                xi = float(xi)
                if not any(abs(xi - s) < 1e-10 for s in solutions):
                    solutions.append(xi)

        return sorted(solutions)

    # ------------------------------------------------------------------
    # Backward-compatible aliases
    # ------------------------------------------------------------------

    def get_point(self, x: float) -> float:
        """
        Линейная интерполяция или экстраполяция в точке x.

        Обратная совместимость — делегирует в :meth:`eval`.

        :param x: Значение x. Type: float
        :return: Интерполированное y. Type: float
        """
        return float(self.eval(x))

    def get_points(self, xs: np.ndarray) -> np.ndarray:
        """
        Батчевая интерполяция массива x-значений.

        Обратная совместимость — делегирует в :meth:`eval`.

        :param xs: Массив x-координат. Type: np.ndarray
        :return: Массив y-значений. Type: np.ndarray
        """
        return np.asarray(self.eval(xs), dtype=float)

    def get_interpolation_point(self, x: float) -> float:
        """
        Оценка сплайна в точке x.

        Обратная совместимость — делегирует в :meth:`eval` со сплайном.

        :param x: Значение x. Type: float
        :return: Значение y сплайна. Type: float
        :raises RuntimeError: Если сплайн не инициализирован
        """
        if self._spline is None:
            raise RuntimeError('Call init_interpolation() first')
        return float(self.eval(x))

    def find_solutions(self, y_value: float, extrapolate: bool = True) -> list[float]:
        """
        Найти все x, где кривая равна y_value.

        Обратная совместимость — делегирует в :meth:`solve`.

        :param y_value: Целевое значение y. Type: float
        :param extrapolate: Искать за пределами крайних точек. Type: bool
        :return: Отсортированный список решений x. Type: list[float]
        """
        return self.solve(y_value, extrapolate=extrapolate)

    # ------------------------------------------------------------------
    # Curve operations (vectorized)
    # ------------------------------------------------------------------

    def transform(
        self,
        mult_y: float = 1.0,
        sum_y: float = 0.0,
        mult_x: float = 1.0,
        sum_x: float = 0.0,
    ) -> Interpolation:
        """
        Возвращает новую кривую с преобразованными координатами.

        Векторная реализация — без поочерёдного добавления точек.

        :param mult_y: Масштаб y. Type: float
        :param sum_y: Сдвиг y. Type: float
        :param mult_x: Масштаб x. Type: float
        :param sum_x: Сдвиг x. Type: float
        :return: Преобразованная кривая. Type: Interpolation
        """
        out = Interpolation(self.x_name, self.y_name, self.is_step)
        new_x = self._x * mult_x + sum_x
        new_y = self._y * mult_y + sum_y
        out._set_sorted_arrays(new_x, new_y)
        return out

    def subtract(self, other: Interpolation) -> Interpolation:
        """
        Возвращает новую кривую = self - other, с точками обеих кривых.

        Векторная реализация — объединяет x обеих кривых, интерполирует,
        вычитает за один проход.

        :param other: Вычитаемая кривая. Type: Interpolation
        :return: Кривая разности. Type: Interpolation
        """
        all_x = np.union1d(self._x, other._x)
        y_self = np.interp(all_x, self._x, self._y)
        y_other = np.interp(all_x, other._x, other._y)
        out = Interpolation(self.x_name, self.y_name)
        out._set_sorted_arrays(all_x, y_self - y_other)
        return out

    def intersection(self, other: Interpolation, method: str | None = None) -> list[float]:
        """
        Найти все x, где self(x) == other(x) — пересечение двух кривых.

        :param other: Вторая кривая. Type: Interpolation
        :param method: Метод интерполяции или None (линейная). Type: Union[str, None]
        :return: Отсортированный список x пересечений. Type: list[float]
        """
        diff = self.subtract(other)
        return diff.solve(0.0, method=method, extrapolate=True)

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    @classmethod
    def from_arrays(
        cls,
        x: np.ndarray,
        y: np.ndarray,
        x_name: str = 'x',
        y_name: str = 'y',
        is_step: bool = False,
    ) -> Interpolation:
        """
        Создать Interpolation из numpy-массивов.

        :param x: Значения x. Type: np.ndarray
        :param y: Значения y. Type: np.ndarray
        :param x_name: Метка x. Type: str
        :param y_name: Метка y. Type: str
        :param is_step: Ступенчатый режим. Type: bool
        :return: Новый объект Interpolation. Type: Interpolation
        """
        obj = cls(x_name, y_name, is_step)
        xa = np.asarray(x, dtype=float)
        ya = np.asarray(y, dtype=float)
        order = np.argsort(xa, kind='stable')
        xs, ys = xa[order], ya[order]
        mask = np.concatenate([xs[:-1] != xs[1:], [True]])
        obj._set_sorted_arrays(xs[mask], ys[mask])
        return obj

    def to_dict(self) -> dict:
        """
        Сериализация кривой в словарь.

        :return: Словарь с ключами 'x_name', 'y_name', 'x', 'y', 'is_step'. Type: dict
        """
        return {
            'x_name': self.x_name,
            'y_name': self.y_name,
            'is_step': self.is_step,
            'x': self._x.tolist(),
            'y': self._y.tolist(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Interpolation:
        """
        Десериализация кривой из словаря.

        :param data: Словарь с ключами 'x', 'y' и опционально 'x_name', 'y_name', 'is_step'. Type: dict
        :return: Новый объект Interpolation. Type: Interpolation
        """
        return cls.from_arrays(
            x=np.array(data['x'], dtype=float),
            y=np.array(data['y'], dtype=float),
            x_name=data.get('x_name', 'x'),
            y_name=data.get('y_name', 'y'),
            is_step=data.get('is_step', False),
        )

    def clone(self) -> Interpolation:
        """
        Создать независимую глубокую копию кривой.

        :return: Новый Interpolation с теми же данными. Type: Interpolation
        """
        return copy.deepcopy(self)

    def __repr__(self) -> str:
        return f'Interpolation({self.x_name!r}, {self.y_name!r}, n={self.num_points})'
