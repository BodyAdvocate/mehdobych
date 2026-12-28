"""Numba JIT compilation utilities with fallback when numba is not installed.

Кэширование (cache=True):
  Numba компилирует функции через LLVM при первом вызове (~1-3 сек).
  С cache=True результат сохраняется в __pycache__ и повторные запуски мгновенны.
  Кэш инвалидируется автоматически при изменении байткода функции или версии Numba.
  Отключить: set_numba_cache(False) или CLI --no-numba-cache.
"""

_numba_cache = True


def _make_njit():
    """
    Создаёт njit-декоратор с текущим значением _numba_cache.

    :return: njit decorator. Type: callable
    """
    try:
        from numba import njit as _real_njit
    except ImportError:

        def _fallback(*args, **_kwargs):
            def decorator(func):
                return func

            if len(args) == 1 and callable(args[0]):
                return args[0]
            return decorator

        return _fallback, False

    def _cached_njit(*args, **kwargs):
        kwargs.setdefault('cache', _numba_cache)
        return _real_njit(*args, **kwargs)

    return _cached_njit, True


njit, HAS_NUMBA = _make_njit()

_numba_mode = 'jit'
_VALID_MODES = frozenset({'jit', 'off', 'parallel'})


def get_numba_mode():
    """
    Get current Numba execution mode.

    :return: 'jit', 'off', or 'parallel'. Type: str
    """
    return _numba_mode


def set_numba_mode(mode):
    """
    Set Numba execution mode.

    :param mode: 'jit', 'off', or 'parallel'. Type: str
    :raises ValueError: if mode is invalid.
    """
    global _numba_mode
    if mode not in _VALID_MODES:
        raise ValueError(f'Invalid numba mode: {mode!r}. Must be one of {_VALID_MODES}')
    _numba_mode = mode


def get_numba_cache():
    """
    Текущее значение флага кэширования Numba.

    :return: True если кэш включён. Type: bool
    """
    return _numba_cache


def set_numba_cache(enabled):
    """
    Включить/выключить кэширование скомпилированных Numba-функций.

    :param enabled: True — кэшировать в __pycache__, False — компилировать каждый раз. Type: bool
    """
    global _numba_cache
    _numba_cache = bool(enabled)
