"""Подключение unfpy: сначала вложенная копия vendor/unfpy, иначе установленный пакет."""
import importlib.metadata as _md
import os
import sys

_VENDOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'vendor')
if os.environ.get('MEHSTEND_USE_INSTALLED_UNFPY') != '1' and os.path.isdir(os.path.join(_VENDOR, 'unfpy')):
    sys.path.insert(0, _VENDOR)

# unfpy/__init__.py спрашивает версию установленного пакета; для вложенной копии её нет
_orig_version = _md.version


def _version(name):
    try:
        return _orig_version(name)
    except _md.PackageNotFoundError:
        if name == 'unfpy':
            return '0.2.5+vendored'
        raise


_md.version = _version

from unfpy.core.numba_utils import HAS_NUMBA  # noqa: E402
from unfpy.esp.database import EquipmentRepository  # noqa: E402
from unfpy.esp.gas_separator import GasSeparator  # noqa: E402
from unfpy.esp.pump import ESPPump  # noqa: E402
from unfpy.pipe.pipe import Pipe  # noqa: E402
from unfpy.pvt.feed import Feed  # noqa: E402
from unfpy.pvt.model import feed_mod_after_separation  # noqa: E402
from unfpy.well.natural_separation import NaturalSeparation  # noqa: E402
import unfpy as _unfpy  # noqa: E402

UNFPY_VERSION = getattr(_unfpy, '__version__', '?')
UNFPY_DIR = os.path.dirname(os.path.abspath(_unfpy.__file__))
ESP_DB_PATH = os.path.join(UNFPY_DIR, 'data', 'esp_db.json')

__all__ = [
    'HAS_NUMBA', 'EquipmentRepository', 'GasSeparator', 'ESPPump', 'Pipe', 'Feed',
    'feed_mod_after_separation', 'NaturalSeparation', 'UNFPY_VERSION', 'ESP_DB_PATH',
]
