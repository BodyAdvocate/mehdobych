"""API-функции для работы с интерполяционными кривыми.

Функции с префиксом ``crv_`` позволяют:

- интерполировать значения кривой (``crv_interpolation``)
- искать решения обратной задачи — x по y (``crv_solve``)
- находить точки пересечения двух кривых (``crv_intersection``)

Все функции принимают массивы x, y и работают без создания объекта Interpolation.
Методы интерполяции: 'linear' (по умолчанию), 'cubic', 'akima'.

Пример::

    from unfpy.api import crv_interpolation, crv_solve, crv_intersection

    x = [0, 1, 2, 3, 4]
    y = [0, 2, 4, 6, 8]

    y_val = crv_interpolation(x, y, 2.5)          # -> 5.0
    x_sols = crv_solve(x, y, 5.0)                  # -> [2.5]
    x_ints = crv_intersection(x, y, x, [1, 1, 1, 1, 1])  # -> пересечения
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from unfpy.core.interpolation import Interpolation


def _make_curve(
    x: np.ndarray | Sequence[float],
    y: np.ndarray | Sequence[float],
    method: str | None = None,
) -> Interpolation:
    """
    Создать и инициализировать Interpolation из массивов.

    :param x: Массив x-значений. Type: Union[np.ndarray, Sequence[float]]
    :param y: Массив y-значений. Type: Union[np.ndarray, Sequence[float]]
    :param method: Метод сплайн-интерполяции или None. Type: Union[str, None]
    :return: Объект Interpolation. Type: Interpolation
    """
    c = Interpolation.from_arrays(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    if method is not None:
        c.init_interpolation(method)
    return c


def crv_interpolation(
    x: np.ndarray | Sequence[float],
    y: np.ndarray | Sequence[float],
    x_val: float | np.ndarray,
    method: str = 'linear',
) -> float | np.ndarray:
    """
    Интерполяция кривой y=f(x) в заданной точке или массиве точек.

    Создаёт интерполяционную кривую по массивам x, y и возвращает
    интерполированное значение(я) в точке x_val.

    :param x: Массив x-координат исходных точек. Type: Union[np.ndarray, Sequence[float]]
    :param y: Массив y-координат исходных точек. Type: Union[np.ndarray, Sequence[float]]
    :param x_val: Значение или массив значений x для интерполяции. Type: Union[float, np.ndarray]
    :param method: Метод интерполяции: 'linear', 'cubic', 'akima'. Type: str. Default: 'linear'
    :return: Интерполированное значение(я) y. Type: Union[float, np.ndarray]
    """
    c = _make_curve(x, y, method if method != 'linear' else None)
    return c.eval(x_val)


def crv_solve(
    x: np.ndarray | Sequence[float],
    y: np.ndarray | Sequence[float],
    y_value: float,
    method: str = 'linear',
    extrapolate: bool = True,
) -> list[float]:
    """
    Поиск всех x, где кривая y=f(x) равна заданному значению y_value.

    Решает обратную задачу интерполяции — находит все точки пересечения
    кривой с горизонтальной линией y = y_value.

    :param x: Массив x-координат исходных точек. Type: Union[np.ndarray, Sequence[float]]
    :param y: Массив y-координат исходных точек. Type: Union[np.ndarray, Sequence[float]]
    :param y_value: Целевое значение y. Type: float
    :param method: Метод интерполяции: 'linear', 'cubic', 'akima'. Type: str. Default: 'linear'
    :param extrapolate: Искать за пределами крайних точек. Type: bool. Default: True
    :return: Отсортированный список найденных x. Type: list[float]
    """
    c = _make_curve(x, y, method if method != 'linear' else None)
    return c.solve(y_value, extrapolate=extrapolate)


def crv_intersection(
    x1: np.ndarray | Sequence[float],
    y1: np.ndarray | Sequence[float],
    x2: np.ndarray | Sequence[float],
    y2: np.ndarray | Sequence[float],
    method: str = 'linear',
) -> list[float]:
    """
    Поиск точек пересечения двух кривых.

    Находит все x, где f1(x) = f2(x), используя вычитание кривых
    и поиск нулей разностной кривой.

    :param x1: Массив x-координат первой кривой. Type: Union[np.ndarray, Sequence[float]]
    :param y1: Массив y-координат первой кривой. Type: Union[np.ndarray, Sequence[float]]
    :param x2: Массив x-координат второй кривой. Type: Union[np.ndarray, Sequence[float]]
    :param y2: Массив y-координат второй кривой. Type: Union[np.ndarray, Sequence[float]]
    :param method: Метод интерполяции: 'linear', 'cubic', 'akima'. Type: str. Default: 'linear'
    :return: Отсортированный список x-координат точек пересечения. Type: list[float]
    """
    c1 = _make_curve(x1, y1, method if method != 'linear' else None)
    c2 = _make_curve(x2, y2, method if method != 'linear' else None)
    return c1.intersection(c2, method=method if method != 'linear' else None)
